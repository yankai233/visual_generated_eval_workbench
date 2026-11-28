from hashlib import sha256
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.data.result_catalog import ResultCatalog
from src.data.sample_identity import atomic_json
from src.matrix.runner import import_run
from src.matrix.tasks import EvaluationTask, TASKS
from src.web.comparison import comparison_router


def test_recorded_wait_is_published_only_for_a_complete_matching_run(tmp_path: Path, monkeypatch) -> None:
    task = "benchmark:timed"
    monkeypatch.setitem(TASKS, task, EvaluationTask("计时", {"timed": "计时"}, ("psnr",), ("api_wait_seconds",)))
    output = tmp_path / "output"
    source = tmp_path / "external-scores"
    manifest = source / "manifest.json"
    atomic_json(manifest, {
        "benchmark": "timed", "run": "batch",
        "samples": [{"pipeline": method, "sample_id": "sample"} for method in ("first", "review")],
    })
    digest = sha256(manifest.read_bytes()).hexdigest()
    atomic_json(source / "psnr.json", {
        "metadata": {"metric": "psnr", "manifest_sha256": digest},
        "model_statistics": {method: {"count": 1, "mean": 25.0} for method in ("first", "review")},
    })
    stored = import_run(source, output / "matrix", "timed", ("psnr",))
    wait = {
        "metadata": {"metric": "api_wait_seconds", "manifest_sha256": digest},
        "model_statistics": {"first": {"count": 1, "mean": 12.5}},
    }
    atomic_json(stored / "api_wait_seconds.json", wait)
    app = FastAPI()
    app.include_router(comparison_router(ResultCatalog(output / "gen", tmp_path / "benchmarks")))
    client = TestClient(app)
    route = "/api/comparison/evaluation/results"
    params = {"task": task, "benchmark": "timed"}
    assert [item["id"] for item in client.get(route, params=params).json()["metrics"]] == ["psnr"]

    (stored / "api_wait_seconds.json").unlink()
    wait["model_statistics"]["review"] = {"count": 1, "mean": 19.25}
    atomic_json(source / "api_wait_seconds.json", wait)
    import_run(source, output / "matrix", "timed", ("psnr", "api_wait_seconds"))
    result = client.get(route, params=params).json()
    assert [item["id"] for item in result["metrics"]] == ["psnr", "api_wait_seconds"]
    assert {row["pipeline"]: row["scores"]["api_wait_seconds"] for row in result["rows"]} == {
        "first": 12.5, "review": 19.25,
    }


def test_evaluation_routes_isolate_tasks_benchmarks_and_enabled_metrics(tmp_path: Path, monkeypatch) -> None:
    task = "benchmark:example-v1"
    other = "benchmark:other"
    monkeypatch.setitem(TASKS, task, EvaluationTask("示例", {"example-v1": "第一版", "example-v2": "第二版"}, ("psnr",)))
    monkeypatch.setitem(TASKS, other, EvaluationTask("其他", {"other": "其他"}, ("nima",)))
    output = tmp_path / "output"
    source = tmp_path / "external-scores"
    manifest = source / "manifest.json"
    atomic_json(manifest, {
        "benchmark": "example-v1", "run": "scored-batch",
        "samples": [{"pipeline": "method", "sample_id": "sample"}],
    })
    digest = sha256(manifest.read_bytes()).hexdigest()
    for metric in ("psnr", "nima"):
        atomic_json(source / f"{metric}.json", {
            "metadata": {"metric": metric, "manifest_sha256": digest},
            "model_statistics": {"method": {"count": 1, "mean": 25.0}},
        })
    stored = import_run(source, output / "matrix", "example-v1", ("psnr",))
    assert stored.name == "scored-batch"
    assert (stored / "manifest.json").read_bytes() == manifest.read_bytes()
    assert not (stored / "nima.json").exists()
    assert import_run(source, output / "matrix", "example-v1", ("psnr", "nima")) == stored
    assert (stored / "nima.json").is_file()
    atomic_json(output / "matrix/example-v1/unfinished/manifest.json", {
        "benchmark": "example-v1", "run": "unfinished",
        "samples": [{"pipeline": "method", "sample_id": "sample"}],
    })

    app = FastAPI()
    app.include_router(comparison_router(ResultCatalog(output / "gen", tmp_path / "benchmarks")))
    client = TestClient(app)
    prefix = "/api/comparison/evaluation"
    catalog = client.get(f"{prefix}/catalog").json()
    assert [entry["id"] for entry in next(value for value in catalog["tasks"] if value["id"] == task)["benchmarks"]] == [
        "example-v1", "example-v2",
    ]
    first = client.get(f"{prefix}/results", params={"task": task, "benchmark": "example-v1"})
    assert first.status_code == 200
    assert first.json() == {
        "metrics": [{"id": "psnr", "label": "PSNR ↑ (dB)", "digits": 2}],
        "run": "scored-batch",
        "rows": [{"pipeline": "method", "sample_count": 1, "scores": {"psnr": 25.0}}],
    }
    second = client.get(f"{prefix}/results", params={"task": task, "benchmark": "example-v2"}).json()
    assert second["run"] is None and second["rows"] == []
    assert client.get(f"{prefix}/results", params={"task": other, "benchmark": "example-v1"}).status_code == 404
    other_result = client.get(f"{prefix}/results", params={"task": other, "benchmark": "other"}).json()
    assert [metric["id"] for metric in other_result["metrics"]] == ["nima"]
