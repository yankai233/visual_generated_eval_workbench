"""Import public VibeEdit examples and the 400 single-task VIBE Level 1 cases."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
import shutil
from urllib.request import urlopen

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VIBE = Path("/home/yankai/work/projects/canvas_instruction/assets/benchmark/vibe_bench/data")
DEST = ROOT / "assets/GenBench/canvas_instruction_edit"
VIBEEDIT_REVISION = "4e8224f12c89fc4d08c7b2c14e527b5f386f108b"
VIBEEDIT_RAW = f"https://raw.githubusercontent.com/ZhaoJingjing713/VibeEdit/{VIBEEDIT_REVISION}/"
VIBEEDIT_PAGE = "https://zhaojingjing713.github.io/VibeEdit/"
TASKS = {"Addition": "添加", "Removal": "删除", "Replacement": "替换", "Translation": "移动"}
MAX_VIBE_SIZE = 1500  # Match the official VIBE gpt.py preprocessing.


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def download(relative: str, target: Path) -> None:
    if target.is_file():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(VIBEEDIT_RAW + relative, timeout=60) as response:
        data = response.read()
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(target)


def copy_asset(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists() or sha256(source) != sha256(target):
        shutil.copyfile(source, target)


def preview(path: Path) -> None:
    with Image.open(path) as image:
        image = image.convert("RGB")
        image.thumbnail((640, 640), Image.Resampling.LANCZOS)
        image.save(path.with_name(path.stem + "-preview.webp"), quality=88)


def composite_vibe(source_path: Path, layer_path: Path) -> Image.Image:
    """Follow upstream's resize-layer, alpha-composite, RGB, long-edge-1500 order."""
    with Image.open(source_path) as opened:
        source = opened.convert("RGBA")
    with Image.open(layer_path) as opened:
        layer = opened.convert("RGBA")
    if layer.size != source.size:
        layer = layer.resize(source.size, Image.Resampling.LANCZOS)
    result = Image.alpha_composite(source, layer).convert("RGB")
    width, height = result.size
    if max(width, height) > MAX_VIBE_SIZE:
        scale = MAX_VIBE_SIZE / max(width, height)
        result = result.resize((int(width * scale), int(height * scale)), Image.Resampling.LANCZOS)
    return result


def vibeedit_cases(app_js: str) -> list[dict]:
    # Read only the gallery literal from the pinned public page; never execute its JS.
    gallery = app_js.split("const gallery=[", 1)[1].split("\n];", 1)[0]
    pattern = r"\{key:'([^']+)',task:'([^']+)',title:'([^']+)',desc:'([^']+)',w:(\d+),h:(\d+)\}"
    cases = [dict(key=k, task=t, title=title, description=desc)
             for k, t, title, desc, _, _ in re.findall(pattern, gallery)]
    if len(cases) != 24 or len({case["key"] for case in cases}) != 24:
        raise ValueError("Pinned VibeEdit gallery must contain 24 unique examples")
    # Four of the five hero examples already occur in the gallery.
    # Figure 6 also shows two examples shipped as page assets but omitted from its gallery.
    return [dict(key="chair", task="modify", title="Recolor the middle chair",
                 description="Change the middle chair to velvet blue while preserving the rest of the room."), *cases,
            dict(key="food", task="modify", title="Change a plate's pattern",
                 description="Change the selected plate's pattern to red-and-white porcelain."),
            dict(key="dessert", task="modify", title="Recolor one dessert",
                 description="Change the selected dessert's color to blue.")]


def build_vibeedit(destination: Path) -> list[dict]:
    snapshot = destination / "provenance/vibeedit-app.js"
    download("app.js", snapshot)
    cases = vibeedit_cases(snapshot.read_text(encoding="utf-8"))
    downloads = [(f"assets/images/{case['key']}-{kind}.webp",
                  destination / f"vibeedit/{case['key']}/{kind}.webp")
                 for case in cases for kind in ("canvas", "output")]
    downloads.append(("assets/images/chair-source.webp", destination / "vibeedit/chair/source.webp"))
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(lambda pair: download(*pair), downloads))
    records = []
    for case in cases:
        directory = Path("vibeedit") / case["key"]
        canvas = destination / directory / "canvas.webp"
        output = destination / directory / "output.webp"
        with Image.open(canvas) as image:
            width, height = image.size
            image.verify()
        with Image.open(output) as image:
            image.verify()
        preview(canvas)
        preview(output)
        display = [{"path": str(directory / "canvas.webp"), "label": "画布指令（模型输入）"},
                   {"path": str(directory / "output.webp"), "label": "VibeEdit 官网结果（展示参考，非 GT）"}]
        if case["key"] == "chair":
            preview(destination / directory / "source.webp")
            display.append({"path": str(directory / "source.webp"), "label": "官网原图（仅供查看）"})
        records.append({
            "id": f"vibeedit-{case['key']}", "task_type": "TI2I",
            "prompt": {"zh": "遵从图中的画布指令进行编辑", "en": "Edit the image following its canvas instructions."},
            "input_images": [str(directory / "canvas.webp")],
            "width": width, "height": height, "seed": 42, "num_inference_steps": 28,
            "source": {"dataset": "VibeEdit", "url": VIBEEDIT_PAGE, "revision": VIBEEDIT_REVISION,
                       "canvas_url": VIBEEDIT_RAW + f"assets/images/{case['key']}-canvas.webp",
                       "output_url": VIBEEDIT_RAW + f"assets/images/{case['key']}-output.webp",
                       "canvas_sha256": sha256(canvas), "output_sha256": sha256(output)},
            "extra": {"title": f"VibeEdit · {case['title']}", "subset": "vibeedit_showcase",
                      "edit_type": case["task"], "input_protocol": "annotated-image-only",
                      "evaluation_instruction": case["description"], "has_ground_truth": False,
                      "preview_images": display,
                      "display_note": "VibeEdit 公开展示示例 · 官网结果仅供参考，非 GT",
                      "reference_output_path": str(directory / "output.webp")},
        })
    return records


def build_vibe(vibe_root: Path, destination: Path) -> list[dict]:
    records = []
    for task, label in TASKS.items():
        manifest = vibe_root / f"Tasks/Level-1-Deictic/{task}/{task}.json"
        rows = json.loads(manifest.read_text(encoding="utf-8"))
        if len(rows) != 100:
            raise ValueError(f"{manifest}: expected 100 samples, got {len(rows)}")
        copy_asset(manifest, destination / f"provenance/vibebench/{task}.json")
        for row in rows:
            if row["meta_info"]["task_type"] != task or row["meta_info"]["dimension"] != "Dim_I":
                raise ValueError(f"Unexpected non-Level-1 task: {row['id']}")
            source = vibe_root / row["file_paths"]["source"]
            layer = manifest.parent / row["file_paths"]["visual_instruction"]
            source_rel = Path("vibebench") / row["file_paths"]["source"]
            directory = Path("vibebench") / task / row["id"]
            layer_rel = directory / "instruction-layer.png"
            annotated_rel = directory / "annotated.png"
            copy_asset(source, destination / source_rel)
            copy_asset(layer, destination / layer_rel)
            annotated = composite_vibe(source, layer)
            annotated.save(destination / annotated_rel)
            preview(destination / annotated_rel)
            source_preview = (destination / source_rel).with_name(source.stem + "-preview.webp")
            if not source_preview.exists():
                preview(destination / source_rel)
            prompt = row["text_prompt"]["input_prompt"]
            records.append({
                "id": f"vibebench-{row['id']}", "task_type": "TI2I", "prompt": prompt,
                "input_images": [str(annotated_rel)], "width": annotated.width, "height": annotated.height,
                "seed": 42, "num_inference_steps": 28,
                "source": {"dataset": "VIBE", "original_id": row["id"], "manifest": str(manifest),
                           "url": "https://huggingface.co/datasets/VIBE-Benchmark/VIBE-Benchmark",
                           "source_path": str(source), "visual_instruction_path": str(layer),
                           "source_sha256": sha256(source), "layer_sha256": sha256(layer),
                           "annotated_sha256": sha256(destination / annotated_rel)},
                "extra": {"title": f"VibeBench Level 1 · {label} · {row['meta_info']['style']}",
                          "subset": "vibebench_level1", "level": 1, "edit_type": task,
                          "original_metadata": row["meta_info"], "has_ground_truth": False,
                          "input_protocol": "annotated-image-and-original-text", "prompt_language": "en",
                          "source_image_path": str(source_rel), "instruction_layer_path": str(layer_rel),
                          "preprocessing": {"layer_resize": "LANCZOS_to_source", "max_input_edge": MAX_VIBE_SIZE},
                          "preview_images": [
                              {"path": str(annotated_rel), "label": "视觉指令（模型输入）"},
                              {"path": str(source_rel), "label": "干净原图（仅供查看）"}],
                          "display_note": "VibeBench Level 1 · 保留官方英文指令 · 无目标 GT"},
            })
        print(f"Imported {task}: {len(rows)}", flush=True)
    return records


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vibe-root", type=Path, default=DEFAULT_VIBE)
    parser.add_argument("--destination", type=Path, default=DEST)
    args = parser.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    copy_asset(args.vibe_root / "README.md", args.destination / "provenance/vibebench/README.md")
    samples = build_vibeedit(args.destination) + build_vibe(args.vibe_root, args.destination)
    if len(samples) != 427 or len({sample["id"] for sample in samples}) != 427:
        raise ValueError("Expected 27 unique VibeEdit examples and 400 VIBE Level 1 samples")
    # Publish the manifest only after all inputs have been prepared successfully.
    manifest = args.destination / "manifest.json.tmp"
    write_json(manifest, {"version": 1, "name": "canvas_instruction_edit", "samples": samples})
    manifest.replace(args.destination / "manifest.json")
    print(f"Built {len(samples)} cases in {args.destination}", flush=True)


if __name__ == "__main__":
    main()
