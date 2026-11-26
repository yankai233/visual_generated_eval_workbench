"""Run and track the 27 VibeEdit showcase cases through the workbench API."""
from __future__ import annotations

import argparse
from collections import Counter
import gc
import hashlib
import json
import os
from pathlib import Path
import time
import urllib.request

from PIL import Image
import yaml

from src.data.benchmark_loader import load_benchmark
from src.data.sample_identity import atomic_json
from src.pipelines.base import GenerationRequest
from src.pipelines.registry import get_pipeline
from src.runtime.job_manager import TERMINAL_STATUSES

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK = "canvas_instruction_edit"
PIPELINES = ("qwen_image_2_1", "flux_3_klein_base")
CONFIG = "canvas27_cpu"


def cohort():
    samples = [s for s in load_benchmark(ROOT / "assets/GenBench", BENCHMARK, "zh")
               if s.extra.get("subset") == "vibeedit_showcase"]
    if len(samples) != 27 or len({s.id for s in samples}) != 27:
        raise ValueError("Expected the 27 unique VibeEdit showcase samples")
    return samples


def api(base, path, body=None):
    request = urllib.request.Request(
        base + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def smoke(directory, pipelines=PIPELINES):
    """Two small denoising steps test real CPU weights and cached decode only."""
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    import torch
    import diffusers
    import transformers

    sample = cohort()[0]
    input_path = directory / "smoke-input.png"
    with Image.open(sample.input_images[0]) as image:
        image = image.convert("RGB")
        # Exercise the non-grid-aligned single-image editing path, not just 256x256.
        image = image.resize((257, 173))
        image.save(input_path)
    results = []
    for name in pipelines:
        config = yaml.safe_load((ROOT / "configs" / name / CONFIG / "config.yaml").read_text())
        print("LOADING", name, flush=True)
        start = time.monotonic()
        adapter = get_pipeline(name).from_pretrained(config, "cpu")
        load_seconds = time.monotonic() - start
        request = GenerationRequest(id="cpu-smoke", task_type="TI2I", prompt=sample.prompt,
            input_images=[input_path], seed=42, width=257, height=173, num_inference_steps=2)
        start = time.monotonic()
        report = lambda step, total: print("STEP", name, step, total, round(time.monotonic()-start, 2), flush=True)
        kwargs = adapter._build_kwargs(request, report, None)
        if name == "qwen_image_2_1":
            # Match the small smoke input instead of upscaling it to 1 MP.
            kwargs.pop("guidance_scale", None)
            kwargs["output_resolution"] = 256
        with adapter._modular_progress_bridge(report, None):
            output = adapter.pipeline(**kwargs)
        images = output["images"] if isinstance(output, dict) else getattr(output, "images", output)
        path = directory / (name + "-smoke.png")
        images[0].save(path)
        with Image.open(path) as image:
            image.load()
            size = list(image.size)
        if name == "flux_3_klein_base" and size != [257, 173]:
            raise ValueError(f"Native Flux edit changed reference dimensions: {size}")
        record = {"pipeline": name, "device": "cpu", "load_seconds": load_seconds,
                  "inference_seconds": time.monotonic()-start, "image": str(path), "size": size,
                  "purpose": "2-step odd-size CPU compatibility smoke, not benchmark output",
                  "torch": torch.__version__, "diffusers": diffusers.__version__,
                  "transformers": transformers.__version__, "visible_cuda_devices": torch.cuda.device_count()}
        results.append(record)
        atomic_json(directory / "smoke.json", results)
        print("SMOKE_OK", json.dumps(record), flush=True)
        del output, images, kwargs, adapter
        gc.collect()


def submit(base, directory, pipelines=PIPELINES):
    job_file = directory / "job_id.json"
    if job_file.exists():
        raise RuntimeError("A job is already recorded here; use watch, not a duplicate submission")
    samples = cohort()
    manifest = ROOT / "assets/GenBench" / BENCHMARK / "manifest.json"
    atomic_json(directory / "cohort.json", {
        "benchmark": BENCHMARK, "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "sample_ids": [s.id for s in samples], "language": "zh",
        "pipelines": list(pipelines),
        "samples": [s.model_dump() for s in samples],
        "protocol": "annotated-image-only; original benchmark dimensions; seed42; 28 steps",
        "flux_prompt_upsampling": False, "reference_outputs_are_ground_truth": False,
    })
    payload = {"input_mode": "benchmark", "save_images": True,
        "benchmarks": [{"name": BENCHMARK, "language": "zh", "sample_ids": [s.id for s in samples]}],
        "pipelines": [{"pipeline": name, "config_name": CONFIG, "gpu_ids": ["cpu"]} for name in pipelines]}
    atomic_json(directory / "submission.json", payload)
    result = api(base, "/api/jobs", payload)
    atomic_json(job_file, {"id": result["id"], "base_url": base})
    atomic_json(directory / "job.json", result)
    print("SUBMITTED", result["id"], "total", result["total"], flush=True)


def watch(base, directory):
    job_id = json.loads((directory / "job_id.json").read_text())["id"]
    pipelines = [p["pipeline"] for p in json.loads((directory / "submission.json").read_text())["pipelines"]]
    previous = None
    while True:
        result = api(base, "/api/jobs/" + job_id)
        atomic_json(directory / "job.json", result)
        state = (result["status"], result["completed"], result["failed"])
        if state != previous:
            print("STATUS", job_id, *state, "of", result["total"], flush=True)
            previous = state
        if result["status"] in TERMINAL_STATUSES:
            break
        if result["failed"]:
            api(base, "/api/jobs/" + job_id + "/pause", {})
            raise RuntimeError("Paused remaining work after an inference failure; inspect job.json")
        time.sleep(30)
    samples = {s.id for s in cohort()}
    counts = Counter()
    durations = {name: [] for name in pipelines}
    seen = set()
    for item in result["results"]:
        pair = (item["pipeline"], item["sample_id"])
        if pair in seen or pair[1] not in samples or pair[0] not in pipelines:
            raise ValueError("Duplicate or unexpected output")
        seen.add(pair)
        if not item["images"]:
            raise ValueError("Completed unit has no saved images")
        for image_path in item["images"]:
            with Image.open(image_path) as image:
                image.load()
                if image.width < 64 or image.height < 64:
                    raise ValueError("Unexpected output size")
        counts[pair[0]] += 1
        # The API's compact result entries omit inference timing. Read the
        # canonical per-output record instead of mistaking total/load time for it.
        record = json.loads((Path(item["output_dir"]) / "result.json").read_text())
        durations[pair[0]].append(record["generation_duration_seconds"])
    summary = {"job_id": job_id, "status": result["status"], "counts": dict(counts),
        "failed": result["failed"], "models": {name: {
            "generated": counts[name], "total_generation_seconds": sum(durations[name]),
            "mean_generation_seconds": sum(durations[name])/len(durations[name]) if durations[name] else None
        } for name in pipelines}, "timing_scope": "inference and saving, excluding model loading",
        "quality_scoring": "visual comparison; showcase outputs are not GT"}
    atomic_json(directory / "summary.json", summary)
    if result["failed"] or any(counts[name] != 27 for name in pipelines):
        raise RuntimeError("Evaluation has incomplete or failed outputs")
    print("COMPLETE", json.dumps(summary), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["smoke", "submit", "watch"])
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--base-url", default="http://127.0.0.1:7861")
    parser.add_argument("--pipelines", nargs="+", choices=PIPELINES, default=list(PIPELINES))
    args = parser.parse_args()
    args.run_dir.mkdir(parents=True, exist_ok=True)
    if args.action == "smoke":
        smoke(args.run_dir, args.pipelines)
    elif args.action == "submit":
        submit(args.base_url, args.run_dir, args.pipelines)
    else:
        watch(args.base_url, args.run_dir)


if __name__ == "__main__":
    main()
