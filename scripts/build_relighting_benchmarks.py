"""Import IC-Light examples and construct documented real-photo visual benchmarks.

The real-photo sets are qualitative adaptations, not the original papers' metric protocols.
Reference relit photos and published demo outputs are display-only, never generation inputs.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import time
import zipfile

os.environ.setdefault("OPENCV_IO_ENABLE_OPENEXR", "1")
import numpy as np
from PIL import Image, ImageOps, ImageDraw
import requests

ROOT = Path(__file__).resolve().parents[1]
RELIGHT = Path('/home/yankai/work/projects/relighting')
METHOD = RELIGHT / 'src/IC-Light'
BENCH = ROOT / 'assets/GenBench'
CACHE = RELIGHT / 'dataset/real_relighting_sources'
MIT_REV = 'a85aa9253065ff836ea97ba1a04b14259a06b3e0'
WILD_REV = '90ab579145da9f3ea998d706c8defd0d4b87641f'
WILD_SCENES = ['statue', 'statue2', 'bike', 'bench2', 'table_tennis', 'foodtruck']
PROMPTS = [
    ('left', 'Left Light', '保持原场景、物体、颜色和纹理，改为从画面左侧照来的暖色光。',
     'Photograph of the same scene, warm directional light from the left, preserve all objects, materials, colors and textures.'),
    ('right', 'Right Light', '保持原场景、物体、颜色和纹理，改为从画面右侧照来的冷色光。',
     'Photograph of the same scene, cool directional light from the right, preserve all objects, materials, colors and textures.'),
    ('top', 'Top Light', '保持原场景、物体、颜色和纹理，改为从上方照来的柔和中性光。',
     'Photograph of the same scene, soft neutral overhead lighting, preserve all objects, materials, colors and textures.'),
]


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url, path, expected_sha=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and (expected_sha is None or sha(path) == expected_sha):
        return path
    partial = path.with_suffix(path.suffix + '.part')
    for attempt in range(4):
        try:
            with requests.get(url, stream=True, timeout=(20, 90)) as response:
                response.raise_for_status()
                with partial.open('wb') as stream:
                    for chunk in response.iter_content(1024 * 1024):
                        stream.write(chunk)
            if expected_sha and sha(partial) != expected_sha:
                raise ValueError(f'Checksum mismatch: {url}')
            os.replace(partial, path)
            print('downloaded', path.name, path.stat().st_size, flush=True)
            return path
        except (requests.RequestException, ValueError):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def fetch_hf_ranges(url, path, size, expected_sha):
    """Resume independently verified byte ranges for slow public HDR downloads."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file() and sha(path) == expected_sha:
        return path
    block_size = 1024 * 1024
    blocks = path.with_suffix(path.suffix + '.chunks')
    blocks.mkdir(exist_ok=True)
    # Preserve complete prefix blocks downloaded by an earlier sequential attempt.
    partial = path.with_suffix(path.suffix + '.part')
    if partial.is_file():
        with partial.open('rb') as stream:
            for index in range(size // block_size):
                data = stream.read(block_size)
                if len(data) != block_size:
                    break
                target = blocks / str(index)
                if not target.exists():
                    target.write_bytes(data)
    def download(index):
        start, end = index * block_size, min(size, (index + 1) * block_size)
        target = blocks / str(index)
        if target.is_file() and target.stat().st_size == end - start:
            return target
        for attempt in range(5):
            try:
                response = requests.get(url, headers={'Range': f'bytes={start}-{end - 1}'}, timeout=(20, 60))
                response.raise_for_status()
                expected_range = f'bytes {start}-{end - 1}/{size}'
                if response.status_code != 206 or response.headers.get('Content-Range') != expected_range or len(response.content) != end - start:
                    raise ValueError('Unexpected HDR download range')
                temp = target.with_suffix('.tmp')
                temp.write_bytes(response.content)
                os.replace(temp, target)
                return target
            except (requests.RequestException, ValueError) as error:
                print('range retry', path.parent.name, path.name, index, attempt + 1, type(error).__name__, flush=True)
                if attempt == 4:
                    raise
                time.sleep(2 ** attempt)
    count = (size + block_size - 1) // block_size
    with ThreadPoolExecutor(max_workers=8) as pool:
        parts = list(pool.map(download, range(count)))
    assembled = path.with_suffix(path.suffix + '.assembled')
    with assembled.open('wb') as output:
        for part in parts:
            with part.open('rb') as stream:
                shutil.copyfileobj(stream, output)
    if sha(assembled) != expected_sha:
        raise ValueError(f'HDR SHA256 mismatch: {path}')
    os.replace(assembled, path)
    print('downloaded+SHA256', path.parent.name, path.name, size, flush=True)
    return path


def asset(directory, source, relative):
    destination = directory / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists() or sha(destination) != sha(source):
        shutil.copy2(source, destination)
    with Image.open(destination) as opened:
        opened.verify()
    return relative


class RemoteZipReader(io.RawIOBase):
    """Seekable HTTP range reader; ZIP CRC checks still validate extracted members."""
    def __init__(self, url):
        self.url, self.position = url, 0
        self.session = requests.Session()
        response = self.session.get(url, headers={'Range': 'bytes=0-0'}, timeout=(20, 60))
        response.raise_for_status()
        if response.status_code != 206:
            raise ValueError(f'Archive does not support partial download: {url}')
        self.length = int(response.headers['Content-Range'].rsplit('/', 1)[1])

    def seekable(self):
        return True

    def seek(self, offset, whence=0):
        self.position = offset if whence == 0 else self.position + offset if whence == 1 else self.length + offset
        return self.position

    def tell(self):
        return self.position

    def read(self, size=-1):
        if size < 0:
            size = self.length - self.position
        end = min(self.length, self.position + size)
        if end <= self.position:
            return b''
        for attempt in range(4):
            try:
                response = self.session.get(self.url, headers={'Range': f'bytes={self.position}-{end - 1}'}, timeout=(20, 90))
                response.raise_for_status()
                if response.status_code != 206 or len(response.content) != end - self.position:
                    raise ValueError('Invalid archive range response')
                self.position = end
                return response.content
            except (requests.RequestException, ValueError):
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)

    def close(self):
        self.session.close()
        super().close()


def size_for(path):
    with Image.open(path) as image:
        w, h = image.size
    scale = 640 / max(w, h)
    return max(256, round(w * scale / 64) * 64), max(256, round(h * scale / 64) * 64)


def write_benchmark(name, samples, description, source_notes):
    directory = BENCH / name
    directory.mkdir(parents=True, exist_ok=True)
    payload = {'version': 1, 'description': description, 'samples': samples}
    (directory / 'manifest.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    files = sorted({entry for s in samples for entry in s['input_images']} |
                   {entry['path'] for s in samples for entry in s['extra'].get('preview_images', [])})
    inventory = [{'path': p, 'sha256': sha(directory / p), 'bytes': (directory / p).stat().st_size} for p in files]
    provenance = directory / 'provenance'
    provenance.mkdir(exist_ok=True)
    (provenance / 'assets.json').write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (directory / 'README.md').write_text(
        f'# {name}\n\n{description}\n\n样本数：{len(samples)}。\n\n{source_notes}\n\n'
        '## 使用和评估边界\n\n'
        '- manifest 的 input_images 是唯一生成输入；preview_images 仅用于查看。\n'
        '- 官方生成结果不是实拍 GT；其他照明下的实拍照片不是当前人工编辑指令的精确 GT。\n'
        '- 未自动计算 PSNR/SSIM 等配对指标。主要检查光照方向响应、主体/材质保持、阴影与合成自然度。\n'
        '- 所有模型运行参数和实际输出保存在平台 output/gen 下。\n'
        '- 重建：在 relight 环境运行 scripts/build_relighting_benchmarks.py；源文件保存在 '
        f'{CACHE}，平台 assets/GenBench 下为自包含图片副本。\n', encoding='utf-8')
    print('BUILT', name, len(samples), flush=True)


def official():
    values = runpy.run_path(str(METHOD / 'db_examples.py'))
    revision = subprocess.check_output(['git', '-C', str(METHOD), 'rev-parse', 'HEAD'], text=True).strip()
    for mode, key in [('fc', 'foreground_conditioned_examples'), ('fbc', 'background_conditioned_examples')]:
        name = f'ic_light_official_{mode}'
        directory = BENCH / name
        samples = []
        for index, row in enumerate(values[key], 1):
            if mode == 'fc':
                foreground, prompt, light, width, height, seed, output = row
                inputs = [asset(directory, METHOD / foreground, f'images/{Path(foreground).name}')]
            else:
                foreground, background, prompt, light, width, height, seed, output = row
                inputs = [asset(directory, METHOD / foreground, f'foreground/{Path(foreground).name}'),
                          asset(directory, METHOD / background, f'background/{Path(background).name}')]
            reference = asset(directory, METHOD / output, f'reference/{Path(output).name}')
            previews = [{'path': p, 'label': ['前景输入', '背景输入'][i]} for i, p in enumerate(inputs)]
            previews.append({'path': reference, 'label': '官方演示结果（非实拍 GT）'})
            samples.append({
                'id': f'{mode}-{index:02d}',
                'task_type': 'Relighting' if mode == 'fc' else 'BackgroundRelighting',
                'prompt': {'zh': prompt, 'en': prompt}, 'input_images': inputs,
                'seed': seed, 'width': width, 'height': height,
                'num_inference_steps': 25 if mode == 'fc' else 20,
                'source': {'origin': 'official_demo', 'url': 'https://github.com/lllyasviel/IC-Light',
                           'revision': revision, 'example_index': index - 1,
                           'photographic_authenticity': 'mixed_or_unverified', 'license': 'upstream repository; individual image provenance not documented'},
                'extra': {'title': f'官方 {mode.upper()} 示例 {index}', 'has_ground_truth': False,
                          'reference_output_path': reference, 'preview_images': previews,
                          'display_note': '官方演示样例；参考为上游生成结果，不属于真实照片 benchmark。高分辨率倍率统一为 1.0。',
                          'ic_light': {'light_source': light, 'highres_scale': 1.0, 'remove_background': True}},
            })
        write_benchmark(name, samples, f'IC-Light 官方 {mode.upper()} 演示样例完整导入。',
                        f'来源：https://github.com/lllyasviel/IC-Light ，commit {revision}，db_examples.py。'
                        '保留原提示词、种子、宽高和光照模式；当前平台倍率 1.0，不承诺逐像素复现上游输出。')


def mit_photos():
    metadata_url = f'https://raw.githubusercontent.com/lmurmann/multi_illumination/{MIT_REV}/scenes.json'
    meta_path = fetch(metadata_url, CACHE / 'mit/scenes.json')
    scenes = [x for x in json.loads(meta_path.read_text()) if x['name'].startswith('everett')]
    # Deterministic, room-diverse selection entirely from the official test split.
    chosen, counts = [], {}
    for scene in sorted(scenes, key=lambda x: (x['room_type'], x['name'])):
        room = scene['room_type']
        if counts.get(room, 0) >= 2:
            continue
        chosen.append(scene)
        counts[room] = counts.get(room, 0) + 1
    for scene in sorted(scenes, key=lambda x: x['name']):
        if len(chosen) >= 12:
            break
        if scene not in chosen:
            chosen.append(scene)
    chosen = chosen[:12]
    def download(scene):
        name = scene['name']
        url = f'https://data.csail.mit.edu/multilum/{name}/{name}_mip2_jpg.zip'
        result = {'scene': name, 'room_type': scene['room_type'], 'url': url}
        existing = {role: CACHE / f'mit/{name}/{role}.jpg' for role in ['source', 'reference']}
        if all(p.is_file() for p in existing.values()):
            result.update(existing)
            return result
        with RemoteZipReader(url) as stream, zipfile.ZipFile(stream) as z:
            for direction, role in [(0, 'source'), (14, 'reference')]:
                candidates = [p for p in z.namelist() if p.endswith(f'/dir_{direction}_mip2.jpg') or p == f'dir_{direction}_mip2.jpg']
                if len(candidates) != 1:
                    raise ValueError(f'Unexpected MIT archive members for {name}: {z.namelist()[:10]}')
                target = CACHE / f'mit/{name}/{role}.jpg'
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(candidates[0]))
                with Image.open(target) as image: image.verify()
                result[role] = target
                print('extracted', name, role, target.stat().st_size, flush=True)
        return result
    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(download, chosen))


def wild_photos():
    import cv2
    root_url = f'https://huggingface.co/datasets/Lez/wildrelight/resolve/{WILD_REV}'
    def download(scene):
        # Verify public LFS SHA-256 values rather than trusting the filename alone.
        response = requests.get(f'https://huggingface.co/api/datasets/Lez/wildrelight/tree/{WILD_REV}/small-aligned/{scene}?recursive=true', timeout=40)
        response.raise_for_status()
        files = {x['path']: x for x in response.json() if x['type'] == 'file'}
        loaded, result = [], {'scene': scene, 'revision': WILD_REV, 'urls': {}}
        for t, role in [(0, 'source'), (5, 'reference')]:
            relative = f'small-aligned/{scene}/photo/time{t}_hdr.exr'
            url = root_url + '/' + relative
            original = fetch_hf_ranges(url, CACHE / f'wildrelight/{scene}/time{t}_hdr.exr',
                                       files[relative]['size'], files[relative]['lfs']['oid'])
            hdr = cv2.imread(str(original), cv2.IMREAD_UNCHANGED)
            if hdr is None or hdr.ndim != 3:
                raise ValueError(f'Cannot decode HDR: {original}')
            hdr = np.maximum(np.nan_to_num(hdr[..., :3][:, :, ::-1], nan=0, posinf=0, neginf=0), 0)
            loaded.append((role, hdr))
            result['urls'][role] = url
        exposure = float(np.percentile(np.concatenate([h.reshape(-1, 3)[::32] for _, h in loaded]), 99))
        for role, hdr in loaded:
            scaled = hdr / max(exposure, 1e-6)
            pixels = np.rint(np.clip((scaled / (1 + scaled)) ** (1 / 2.2), 0, 1) * 255).astype(np.uint8)
            target = CACHE / f'wildrelight/{scene}/{role}.png'
            Image.fromarray(pixels).save(target)
            result[role] = target
        result['tone_mapping'] = {'operator': 'Reinhard then power 1/2.2', 'shared_exposure': exposure, 'exposure_shared_between_source_and_reference': True}
        return result
    with ThreadPoolExecutor(max_workers=2) as pool:
        return list(pool.map(download, WILD_SCENES))


def real_fc(name, photos, origin, notes):
    directory, samples = BENCH / name, []
    for index, photo in enumerate(photos):
        source = asset(directory, photo['source'], f"images/{photo['scene']}/source{photo['source'].suffix}")
        reference = asset(directory, photo['reference'], f"images/{photo['scene']}/other_lighting{photo['reference'].suffix}")
        width, height = size_for(photo['source'])
        for tag, light, zh, en in PROMPTS:
            provenance = {k: v for k, v in photo.items() if k not in {'source', 'reference'}}
            provenance.update(origin=origin, capture_type='real_photograph', license='CC BY' if origin == 'MIT Multi-Illumination' else 'CC BY 4.0')
            samples.append({
                'id': f"{photo['scene']}-{tag}", 'task_type': 'Relighting',
                'prompt': {'zh': zh, 'en': en}, 'input_images': [source],
                'seed': 20000 + index, 'width': width, 'height': height, 'num_inference_steps': 25,
                'source': provenance,
                'evaluation_focus': ['光照方向与色彩响应', '原有几何、物体数量和材质保持', '阴影与高光是否自然'],
                'extra': {'title': f"{photo['scene']} · {tag}", 'has_ground_truth': False,
                          'reference_output_path': reference,
                          'preview_images': [{'path': source, 'label': '真实原图'}, {'path': reference, 'label': '同场景另一光照实拍（非本指令 GT）'}],
                          'display_note': '真实拍摄；方向编辑指令为本地构造。保留整图，不进行前景抠图；实拍对照仅用于参考。',
                          'ic_light': {'light_source': light, 'highres_scale': 1.0, 'remove_background': False, 'prompt_en': en}},
            })
    write_benchmark(name, samples, f'{origin} 真实场景方向重打光定性子集。', notes)


def real_background(wild, mit):
    name = 'ic_light_real_backgrounds'
    directory, samples = BENCH / name, []
    for index, foreground in enumerate(wild):
        for variant in range(2):
            background = mit[(2 * index + variant) % len(mit)]
            fg = asset(directory, foreground['source'], f"foreground/{foreground['scene']}.png")
            bg = asset(directory, background['source'], f"background/{background['scene']}.jpg")
            width, height = size_for(foreground['source'])
            zh = '保留第一张图的主体外观，将主体放入第二张图的背景，并使主体的光照、阴影和色彩与背景协调。'
            en = 'Photograph of the foreground subject in the supplied background, consistent scene lighting and shadows, preserve subject identity, materials and details.'
            samples.append({
                'id': f"{foreground['scene']}-bg{variant + 1}", 'task_type': 'BackgroundRelighting',
                'prompt': {'zh': zh, 'en': en}, 'input_images': [fg, bg],
                'seed': 30000 + index * 2 + variant, 'width': width, 'height': height, 'num_inference_steps': 20,
                'source': {'origin': 'WildRelight + MIT Multi-Illumination', 'capture_type': 'real_photograph',
                           'foreground_url': foreground['urls']['source'], 'background_url': background['url'],
                           'license': 'foreground CC BY 4.0; background CC BY'},
                'evaluation_focus': ['主体外观与材质保持', '主体与背景光色协调', '抠图边界和合成自然度'],
                'extra': {'title': f"{foreground['scene']} → {background['room_type']}", 'has_ground_truth': False,
                          'preview_images': [{'path': fg, 'label': '真实前景输入（自动抠图）'}, {'path': bg, 'label': '真实背景输入'}],
                          'display_note': '两张输入均来自真实拍摄。跨场景配对为本地构造，没有目标合成 GT；背景可能被重新生成。',
                          'ic_light': {'light_source': 'Use Background Image', 'highres_scale': 1.0, 'remove_background': True, 'prompt_en': en}},
            })
    write_benchmark(name, samples, '真实前景＋真实背景的光照协调测试集。',
                    '前景来自 WildRelight 的真实物体场景，背景来自 MIT 官方 test split。'
                    '这些是新构造的定性测试配对，不是两篇论文的原始测试协议。')


def contact_sheet(photos, path):
    canvas = Image.new('RGB', (4 * 300, ((len(photos) + 3) // 4) * 230), 'white')
    draw = ImageDraw.Draw(canvas)
    for i, photo in enumerate(photos):
        with Image.open(photo['source']) as opened:
            preview = ImageOps.contain(opened.convert('RGB'), (292, 200))
        x, y = (i % 4) * 300 + 4, (i // 4) * 230
        canvas.paste(preview, (x, y))
        draw.text((x, y + 204), photo['scene'], fill='black')
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(path)


def real_portraits(mit):
    """Small, explicitly attributed real portrait set for the foreground-oriented fbc model."""
    portraits = [
        ('eileen_collins', 'NASA / Eileen Collins',
         'https://raw.githubusercontent.com/scikit-image/scikit-image/v0.24.0/skimage/data/astronaut.png',
         'https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.astronaut'),
        ('grace_hopper', 'James S. Davis / U.S. Navy / Grace Hopper',
         'https://raw.githubusercontent.com/matplotlib/matplotlib/v3.10.0/lib/matplotlib/mpl-data/sample_data/grace_hopper.jpg',
         'https://commons.wikimedia.org/wiki/File:Grace_Hopper.jpg'),
    ]
    by_scene = {p['scene']: p for p in mit}
    preferred = ['everett_living2', 'everett_living4', 'everett_lobby1', 'everett_lobby11', 'everett_dining1', 'everett_kitchen2']
    backgrounds = [by_scene[n] for n in preferred if n in by_scene]
    name, samples = 'ic_light_real_portraits_fbc', []
    directory = BENCH / name
    for subject, credit, url, source_page in portraits:
        original = fetch(url, CACHE / f'portraits/{subject}{Path(url).suffix}')
        fg = asset(directory, original, f'foreground/{subject}{original.suffix}')
        width, height = size_for(original)
        for index, background in enumerate(backgrounds):
            bg = asset(directory, background['source'], f"background/{background['scene']}.jpg")
            en = 'Portrait photograph, preserve the person, face, hairstyle and clothing, natural indoor lighting consistent with the supplied background.'
            zh = '保留人物身份、面部、发型和服装，根据提供的室内背景调整人物光照，生成自然协调的人像。'
            samples.append({
                'id': f'{subject}-bg{index + 1}', 'task_type': 'BackgroundRelighting',
                'prompt': {'zh': zh, 'en': en}, 'input_images': [fg, bg],
                'seed': 40000 + index, 'width': width, 'height': height, 'num_inference_steps': 20,
                'source': {'origin': 'Public-domain portrait + MIT Multi-Illumination',
                           'capture_type': 'real_photograph', 'credit': credit,
                           'foreground_url': url, 'foreground_source_page': source_page,
                           'background_url': background['url'],
                           'license': 'foreground public domain; background CC BY'},
                'evaluation_focus': ['人物身份及服装保持', '人像与室内背景光色协调', '头发边界及背景合成'],
                'extra': {'title': f'{subject} · {background["room_type"]}', 'has_ground_truth': False,
                          'preview_images': [{'path': fg, 'label': '真实人像输入'}, {'path': bg, 'label': '真实室内背景'}],
                          'display_note': '真实照片；2 位人物 × 6 个背景的定性补充集，没有目标合成 GT。',
                          'ic_light': {'light_source': 'Use Background Image', 'highres_scale': 1.0, 'remove_background': True, 'prompt_en': en}},
            })
    write_benchmark(name, samples, '真实人像背景重打光补充集，明确区分两位人物与十二组测试配对。',
                    'Eileen Collins：NASA 公共领域照片，scikit-image v0.24.0 分发版本。'
                    'Grace Hopper：James S. Davis / U.S. Navy 公共领域照片，Matplotlib v3.10.0 分发版本。'
                    '逐图来源页面见 manifest。背景来自 MIT test split，许可 CC BY。')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--official-only', action='store_true')
    parser.add_argument('--portraits-only', action='store_true')
    args = parser.parse_args()
    if args.portraits_only:
        real_portraits(mit_photos())
        return
    official()
    if args.official_only:
        return
    mit = mit_photos()
    real_fc('ic_light_real_mit', mit, 'MIT Multi-Illumination',
            '来源：https://projects.csail.mit.edu/illumination/ 。固定 SDK commit ' + MIT_REV +
            '，只选择 everett 前缀的官方 test scenes。原始 JPG mip2，无生成式修图。源方向 0，另一个实拍方向 14 仅展示。')
    contact_sheet(mit, ROOT / 'output/relighting-integration/mit-sources.jpg')
    wild = wild_photos()
    real_fc('ic_light_real_wildrelight', wild, 'WildRelight',
            '来源：https://huggingface.co/datasets/Lez/wildrelight ，固定 revision ' + WILD_REV +
            '，small-aligned 子集，time0 输入/time5 对照。此为手选子集，不声称使用论文原始 test split。'
            '原始 EXR 校验 LFS SHA256；使用每个场景两张图共同的曝光尺度进行 Reinhard+gamma 转为 RGB。')
    contact_sheet(wild, ROOT / 'output/relighting-integration/wildrelight-sources.jpg')
    real_background(wild, mit)
    real_portraits(mit)
    print('ALL RELIGHTING BENCHMARKS READY', flush=True)


if __name__ == '__main__':
    main()
