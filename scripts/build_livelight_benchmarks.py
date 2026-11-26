"""Build reproducible, unpaired visual-control cases from local public examples."""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
SOURCES = Path("/home/yankai/work/projects/relighting/src/IC-Light")
SUBJECTS = [
    ("full_body", "i1.webp", "全身人像与白背景", "full-body portrait"),
    ("portrait", "i10.png", "强明暗人像", "portrait with existing shadows"),
    ("scene", "i11.png", "植被与雕像场景", "statue and vegetation"),
    ("toy", "i13.png", "织物纹理玩偶", "textured doll"),
    ("animal", "i15.png", "毛发与运动姿态", "dog with fur"),
    ("reflective", "i16.png", "彩色反光表面", "reflective sculpture"),
]
GROUPS = {
    "relighting_direction_v1": [
        ("left", "左侧白光", "white light from the left", {"u": 0.2, "v": 0.5}),
        ("right", "右侧白光", "white light from the right", {"u": 0.8, "v": 0.5}),
        ("top", "上方白光", "white light from above", {"u": 0.5, "v": 0.2}),
        ("bottom", "下方白光", "white light from below", {"u": 0.5, "v": 0.8}),
    ],
    "relighting_color_v1": [
        ("white", "左侧白光", "white light from the left", {"color": [1.0, 1.0, 1.0]}),
        ("warm", "左侧暖橙光", "warm orange light from the left", {"color": [1.0, 0.7, 0.4]}),
        ("cool", "左侧冷蓝光", "cool blue light from the left", {"color": [0.4, 0.7, 1.0]}),
    ],
    "relighting_intensity_v1": [
        ("low", "左侧弱白光，强度0.5", "left white light, intensity 0.5", {"intensity": 0.5}),
        ("medium", "左侧白光，强度1.0", "left white light, intensity 1.0", {"intensity": 1.0}),
        ("high", "左侧强白光，强度1.5", "left white light, intensity 1.5", {"intensity": 1.5}),
    ],
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    revision = subprocess.check_output(["git", "-C", str(SOURCES), "rev-parse", "HEAD"], text=True).strip()
    for name, variants in GROUPS.items():
        folder = ROOT / "assets/GenBench" / name
        images = folder / "images"
        images.mkdir(parents=True, exist_ok=True)
        samples, provenance = [], []
        for subject, filename, zh, en in SUBJECTS:
            source = SOURCES / "imgs" / filename
            target = images / f"{subject}.png"
            with Image.open(source) as original:
                # Preserve aspect ratio; a fixed gray border avoids geometric distortion.
                prepared = ImageOps.pad(original.convert("RGB"), (512, 512),
                    method=Image.Resampling.LANCZOS, color=(127, 127, 127))
                prepared.save(target)
            provenance.append({"subject": subject, "source_file": str(source),
                "source_url": f"https://github.com/lllyasviel/IC-Light/blob/{revision}/imgs/{filename}",
                "source_sha256": sha(source), "prepared_file": f"images/{subject}.png",
                "prepared_sha256": sha(target)})
            for variant, zh_light, en_light, values in variants:
                light = {"u": 0.2, "v": 0.5, "z_rel": 0.66, "intensity": 1.0,
                         "color": [1.0, 1.0, 1.0], **values}
                samples.append({
                    "id": f"{subject}_{variant}", "task_type": "LightGuidedRelighting",
                    "prompt": {"zh": f"{zh}：{zh_light}；保持主体身份、形状与纹理。",
                               "en": f"Relight the {en} with {en_light}; preserve identity, shape and texture."},
                    "input_images": [f"images/{subject}.png"], "seed": 42,
                    "width": 512, "height": 512, "num_inference_steps": 4,
                    "extra": {"relighting": light, "subject": subject, "variant": variant,
                              "has_ground_truth": False, "evaluation_protocol": "unpaired_visual_control_v1",
                              "recommended_pipeline": "livelight", "prompt_role": "description_only_for_LiveLight"},
                    "comparison": {"subject": subject, "axis": name, "variant": variant},
                    "evaluation_focus": ["target light response", "appearance preservation", "shadow plausibility"],
                })
        manifest = folder / "manifest.json"
        manifest.write_text(json.dumps(samples, ensure_ascii=False, indent=2) + "\n")
        prov = folder / "provenance"
        prov.mkdir(exist_ok=True)
        (prov / "sources.json").write_text(json.dumps({"repository": "https://github.com/lllyasviel/IC-Light",
            "revision": revision, "sources": provenance, "manifest_sha256": sha(manifest),
            "preprocessing": "aspect-preserving Lanczos resize and centered gray letterbox to 512x512",
            "has_ground_truth": False}, ensure_ascii=False, indent=2) + "\n")
        (folder / "README.md").write_text(f'''# {name}

{len(samples)} 个光源引导的重打光视觉检查样例，来自 IC-Light 官方仓库已有输入图。
来源、revision、原文件与处理后图片 SHA256 见 provenance/sources.json。

这些是新整理的无配对 GT 控制检查集，不是 LiveLight/IC-Light 论文正式 benchmark。
不能据此计算 PSNR、SSIM、LPIPS-to-GT 或声称论文指标复现；生成成功率不等于质量通过率。
同一图片的条件变体使用相同 seed=42，便于比较光照变化。
输入按比例缩放并补灰边至512×512，未使用生成图作为GT。

选择 LiveLight/default，4步，推荐开启CPU Offload。extra.relighting 是实际数值光照条件；
prompt 仅描述预期效果，LiveLight 不读取文本。颜色组同时改变RGB能量，不能把亮度差单独归因于色相。
其他重光照模型可能不理解本参数，不能直接将其输出视为同条件对比。
复现构建：python scripts/build_livelight_benchmarks.py。
''')
        print(name, len(samples), sha(manifest))


if __name__ == "__main__":
    main()
