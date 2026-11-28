"""Read score summaries for registered benchmarks without loading metric models."""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import math
from pathlib import Path

from src.data.result_catalog import read_object
from src.matrix.tasks import METRICS, TASKS


def evaluation_catalog() -> list[dict]:
    return [
        {
            "id": key, "label": task.label,
            "benchmarks": [{"id": name, "label": label} for name, label in task.benchmarks.items()],
        }
        for key, task in TASKS.items()
    ]


def run_directory(root: Path, benchmark: str, run: str | None = None) -> Path:
    parts = (benchmark,) if run is None else (benchmark, run)
    if any(not part or part.startswith(".") or Path(part).name != part for part in parts):
        raise ValueError("非法的评测 Benchmark 或批次 ID")
    path = root.joinpath(*parts)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("评测批次目录在结果根目录之外")
    return path


def read_run(directory: Path, benchmark: str, expected_run: str | None = None) -> tuple[str, str, Counter] | None:
    """Return the run ID, snapshot digest and per-method image counts."""
    try:
        raw = (directory / "manifest.json").read_bytes()
        manifest = json.loads(raw)
        run = manifest["run"]
        if not isinstance(run, str) or manifest["benchmark"] != benchmark or (expected_run is not None and run != expected_run):
            return None
        cases = Counter((row["pipeline"], row["sample_id"]) for row in manifest["samples"])
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not cases or any(count != 1 for count in cases.values()):
        return None
    return run, hashlib.sha256(raw).hexdigest(), Counter(model for model, _ in cases)


def read_scores(path: Path, metric: str, fingerprint: str, counts: Counter) -> dict:
    artifact = read_object(path)
    metadata = artifact.get("metadata")
    stats = artifact.get("model_statistics")
    if not isinstance(metadata, dict) or not isinstance(stats, dict):
        return {}
    if metadata.get("metric") != metric or metadata.get("manifest_sha256") != fingerprint:
        return {}
    count_key, value_key = ("count_per_set", "score") if metric == "fid" else ("count", "mean")
    scores = {}
    for model, summary in stats.items():
        if model not in counts or not isinstance(summary, dict) or summary.get(count_key) != counts[model]:
            continue
        value = summary.get(value_key)
        is_number = type(value) in (int, float) and math.isfinite(value)
        if is_number or (metric == "psnr" and value == "Infinity"):
            scores[model] = value
    return scores


def evaluation_results(root: Path, task_id: str, benchmark: str) -> dict:
    task = TASKS.get(task_id)
    if task is None or benchmark not in task.benchmarks:
        raise ValueError("该任务未配置这个评测 Benchmark")
    metrics = [
        {"id": name, "label": METRICS[name][0], "digits": METRICS[name][1]}
        for name in task.metrics
    ]
    response = {"metrics": metrics, "run": None, "rows": []}
    benchmark_dir = run_directory(root, benchmark)
    # Discovery uses published snapshots. Unfinished or invalid runs cannot hide prior results.
    manifests = sorted(
        (file for file in benchmark_dir.glob("*/manifest.json") if not file.parent.name.startswith(".")),
        key=lambda file: (file.stat().st_mtime_ns, file.parent.name),
        reverse=True,
    )
    for manifest in manifests:
        directory = run_directory(root, benchmark, manifest.parent.name)
        snapshot = read_run(directory, benchmark, expected_run=directory.name)
        if snapshot is None:
            continue
        run, fingerprint, counts = snapshot
        scores = {name: read_scores(directory / f"{name}.json", name, fingerprint, counts) for name in task.metrics}
        recorded = []
        for name in task.recorded_metrics:
            values = read_scores(directory / f"{name}.json", name, fingerprint, counts)
            if values.keys() == counts.keys():
                scores[name] = values
                recorded.append({"id": name, "label": METRICS[name][0], "digits": METRICS[name][1]})
        rows = []
        for model in sorted(counts):
            values = {name: values[model] for name, values in scores.items() if model in values}
            if values:
                rows.append({"pipeline": model, "sample_count": counts[model], "scores": values})
        if rows:
            return {"metrics": [*metrics, *recorded], "run": run, "rows": rows}
    return response
