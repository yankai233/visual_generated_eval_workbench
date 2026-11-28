"""Import existing scores or evaluate selected Workbench metrics offline."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from urllib.parse import unquote

from src.data.benchmark_loader import load_benchmark
from src.data.result_catalog import ResultCatalog
from src.data.sample_identity import atomic_json
from src.matrix.store import read_run, read_scores, run_directory
from src.matrix.tasks import TASKS
from src.utils.paths import BENCHMARK_ROOT, GEN_OUTPUT_ROOT, MATRIX_OUTPUT_ROOT, PROJECT_ROOT


def import_run(source: Path, root: Path, benchmark: str, metrics: Sequence[str]) -> Path:
    """Publish verified artifacts while preserving the snapshot bytes used by their hashes."""
    snapshot = read_run(source, benchmark)
    if snapshot is None:
        raise ValueError("缺少有效的评测清单，或清单中的 Benchmark 不符")
    run, fingerprint, counts = snapshot
    files = ["manifest.json"]
    for metric in metrics:
        artifact = source / f"{metric}.json"
        if artifact.is_file():
            if set(read_scores(artifact, metric, fingerprint, counts)) != counts.keys():
                raise ValueError(f"{metric} 的分数文件与评测清单不匹配")
            files.append(artifact.name)
    if len(files) == 1:
        raise ValueError("没有找到本任务配置的指标结果")

    destination = run_directory(root, benchmark, run)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".import-", dir=destination.parent) as temporary:
        staged = Path(temporary) / destination.name
        staged.mkdir()
        for name in files:
            shutil.copyfile(source / name, staged / name)
        try:
            staged.rename(destination)
        except OSError:
            if not destination.is_dir():
                raise
            reference = destination / "manifest.json"
            if not reference.is_file() or reference.read_bytes() != (staged / reference.name).read_bytes():
                raise ValueError(f"已存在不同清单的评测批次: {destination}") from None
            for name in files[1:]:
                path = destination / name
                if path.exists() and path.read_bytes() != (staged / name).read_bytes():
                    raise ValueError(f"已存在不同内容的评测结果: {path}") from None
            for name in files[1:]:
                try:
                    os.link(staged / name, destination / name)
                except FileExistsError:
                    if (destination / name).read_bytes() != (staged / name).read_bytes():
                        raise ValueError(f"已存在不同内容的评测结果: {destination / name}") from None
    return destination


def capture_run(catalog: ResultCatalog, benchmark: str, run: str) -> dict:
    """Freeze the selected published output paths and their benchmark references."""
    cases = {sample.id: sample for sample in load_benchmark(catalog.benchmark_root, benchmark)}
    rows = []
    seen = set()
    prefix = "/files/output/"
    for result in catalog.records(f"benchmark:{benchmark}", derive_benchmark_identity=False):
        if result["run_id"] != run:
            continue
        sample_id = result["sample_id"]
        key = result["pipeline"], sample_id
        if key in seen or sample_id not in cases or len(result["image_urls"]) != 1:
            raise ValueError(f"评测批次中样本重复、缺少 Benchmark 或有多张生成图: {key}")
        seen.add(key)
        url = result["image_urls"][0]
        if not url.startswith(prefix):
            raise ValueError(f"评测批次的生成图路径无效: {url}")
        image = (catalog.output_root / unquote(url.removeprefix(prefix))).resolve(strict=True)
        if not image.is_relative_to(catalog.root):
            raise ValueError("生成图路径在工作台生成结果目录之外")
        sample = cases[sample_id]
        row = {"pipeline": key[0], "sample_id": sample_id, "generated": str(image)}
        if sample.input_images:
            row["source"] = sample.input_images[0]
        if target := sample.extra.get("target_image_path"):
            row["target"] = str((catalog.benchmark_root / benchmark / target).resolve(strict=True))
        rows.append(row)
    if not rows:
        raise ValueError(f"{benchmark} 中没有批次 {run} 的生成结果")
    return {"benchmark": benchmark, "run": run, "samples": sorted(rows, key=lambda r: (r["pipeline"], r["sample_id"]))}


def evaluate_run(args: argparse.Namespace, metrics: Sequence[str]) -> Path:
    output = run_directory(MATRIX_OUTPUT_ROOT, args.benchmark, args.run)
    manifest = output / "manifest.json"
    if not manifest.exists():
        data = capture_run(ResultCatalog(GEN_OUTPUT_ROOT, BENCHMARK_ROOT), args.benchmark, args.run)
        atomic_json(manifest, data)
    snapshot = read_run(output, args.benchmark, expected_run=args.run)
    if snapshot is None:
        raise ValueError(f"评测清单无效: {manifest}")
    _, fingerprint, counts = snapshot
    pending = [
        metric for metric in metrics
        if set(read_scores(output / f"{metric}.json", metric, fingerprint, counts)) != counts.keys()
    ]
    if not pending:
        return output

    # The tested scoring engine runs in its own environment. The web process
    # never imports it or allocates a GPU when a user views saved scores.
    engine_root = args.engine_root.resolve()
    if not (engine_root / "matrics" / "benchmark.py").is_file():
        raise ValueError(f"找不到已验证的图像评测实现: {engine_root}")
    sys.path.insert(0, str(engine_root))
    from matrics.benchmark import evaluate

    samples = json.loads(manifest.read_bytes())["samples"]
    with TemporaryDirectory(prefix=".scores-", dir=output) as temporary:
        for metric in pending:
            path = Path(temporary) / f"{metric}.json"
            evaluate(metric, args.device, args.model_root, 768, samples, fingerprint, path)
            if set(read_scores(path, metric, fingerprint, counts)) != counts.keys():
                raise ValueError(f"{metric} 的分数文件与评测清单不匹配")
            path.replace(output / path.name)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import", help="import an already scored run")
    importer.add_argument("source", type=Path)
    runner = commands.add_parser("evaluate", help="score a published generation run")
    for command in (importer, runner):
        command.add_argument("--task", choices=TASKS, required=True)
        command.add_argument("--benchmark", required=True)
    runner.add_argument("--run", required=True)
    runner.add_argument("--metrics", nargs="+", help="optional subset of the task's enabled metrics")
    runner.add_argument("--device", default="cpu")
    runner.add_argument("--engine-root", type=Path, default=PROJECT_ROOT.parent / "relighting")
    runner.add_argument("--model-root", type=Path, default=Path.home() / "work/data/models/encoder")
    args = parser.parse_args()
    task = TASKS[args.task]
    if args.benchmark not in task.benchmarks:
        parser.error("该任务未配置这个评测 Benchmark")
    try:
        if args.command == "import":
            result = import_run(args.source, MATRIX_OUTPUT_ROOT, args.benchmark, (*task.metrics, *task.recorded_metrics))
        else:
            metrics = tuple(dict.fromkeys(args.metrics or task.metrics))
            if not set(metrics).issubset(task.metrics):
                parser.error("只能运行该任务启用的指标")
            result = evaluate_run(args, metrics)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(result)


if __name__ == "__main__":
    main()
