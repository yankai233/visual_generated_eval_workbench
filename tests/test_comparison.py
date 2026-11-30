from __future__ import annotations

import io
import json
import queue
import threading
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from src.data.result_catalog import ResultCatalog
from src.data.sample_identity import atomic_json, input_identity, prepare_sample
from src.data.schemas import SampleModel
from src.web.comparison import comparison_router
from src.runtime.gpu_worker import run_gpu_worker


def test_identity_uses_ordered_image_content_and_prompt_not_generation_parameters(tmp_path: Path) -> None:
    red = tmp_path / "a.png"
    red_copy = tmp_path / "different-upload.png"
    blue = tmp_path / "b.png"
    Image.new("RGB", (8, 8), "red").save(red)
    Image.new("RGBA", (8, 8), "red").save(red_copy)
    Image.new("RGB", (8, 8), "blue").save(blue)
    sample = {"task_type": "MultiReference", "prompt": "test", "input_images": [str(red), str(blue)]}
    digest = input_identity(sample)["fingerprint"]
    assert input_identity({**sample, "input_images": [str(red_copy), str(blue)], "seed": 900, "num_inference_steps": 1})["fingerprint"] == digest
    assert input_identity({**sample, "prompt": "different"})["fingerprint"] != digest
    assert input_identity({**sample, "input_images": [str(blue), str(red)]})["fingerprint"] != digest


def test_archive_survives_upload_deletion_and_preserves_repeated_samples(tmp_path: Path) -> None:
    original = tmp_path / "upload.png"
    Image.new("RGB", (8, 8), "red").save(original)
    root = tmp_path / "gen"
    sample = SampleModel(id="one", task_type="TI2I", prompt="edit", input_images=[str(original)])
    first = prepare_sample(sample, "users", root)
    second = prepare_sample(sample.model_copy(update={"id": "two", "seed": 2}), "users", root)
    assert first.comparison["case_id"] == second.comparison["case_id"]
    assert first.id != second.id  # one batch can repeat an input without overwriting outputs
    original.unlink()
    assert Path(first.input_images[0]).is_file()
    assert input_identity(first.model_dump())["fingerprint"] == first.comparison["input_fingerprint"]


def add_result(root: Path, pipeline: str, run: str, sample: SampleModel, source: str = "users", config: str = "default", legacy: bool = False, image_count: int = 1, generation_duration_seconds: float | None = 2.5) -> Path:
    prepared = sample if legacy else prepare_sample(sample, source, root)
    directory = root / pipeline / ("users" if source == "users" else source.removeprefix("benchmark:")) / f"{prepared.id}-{run}"
    directory.mkdir(parents=True)
    images = []
    for index in range(image_count):
        path = directory / f"generated_{index}.png"
        Image.new("RGB", (8, 8), "green").save(path)
        images.append(str(path))
    atomic_json(directory / "request.json", prepared.model_dump())
    atomic_json(directory / "result.json", {
        "status": "completed", "pipeline": pipeline, "sample_id": prepared.id,
        "job_id": run, "batch_started_at": run, "config_name": config,
        "images": images, "comparison": prepared.comparison,
        "generation_duration_seconds": generation_duration_seconds,
    })
    return directory


def test_comparison_alignment_variants_filters_missing_and_pagination(tmp_path: Path) -> None:
    root = tmp_path / "gen"
    a = SampleModel(id="a", prompt="same")
    b = SampleModel(id="b", prompt="different")
    add_result(root, "method_a", "001", a)
    add_result(root, "method_a", "003", a, config="cfg2", image_count=2)
    add_result(root, "method_b", "002", a.model_copy(update={"id": "independent-upload", "seed": 99}))
    add_result(root, "method_a", "004", b)
    catalog = ResultCatalog(root, tmp_path / "benchmarks")
    columns = [{"pipeline": "method_a"}, {"pipeline": "method_b"}]
    view = catalog.view({"source": "users", "columns": columns})
    assert view["total"] == 2
    paired = next(row for row in view["rows"] if row["prompt"] == "same")
    assert [len(cell) for cell in paired["cells"]] == [2, 1]
    assert paired["cells"][0][0]["run_id"] == "003"
    assert len(paired["cells"][0][0]["image_urls"]) == 2
    assert not paired["different_inputs"]
    assert next(row for row in view["rows"] if row["prompt"] == "different")["cells"][1] == []
    assert catalog.view({"source": "users", "columns": columns, "only_common": True})["total"] == 1
    assert catalog.view({"source": "users", "columns": columns, "query": "different"})["total"] == 1
    assert len(catalog.view({"source": "users", "columns": columns, "page_size": 1})["rows"]) == 1
    filtered = catalog.view({"source": "users", "columns": [{"pipeline": "method_a", "config_name": "default", "run_id": "001"}]})
    assert len(filtered["rows"][0]["cells"][0]) == 1
    assert filtered["rows"][0]["cells"][0][0]["generation_duration_seconds"] == 2.5


def test_editing_mode_filters_same_model_and_preserves_unclassified_results(tmp_path: Path) -> None:
    root = tmp_path / "gen"
    source = "benchmark:test"
    sample = SampleModel(id="paired", prompt="edit")
    add_result(root, "flash", "01", sample, source, config="commercial_v4")
    add_result(root, "flash", "02", sample, source, config="commercial_v5_agent_once")
    add_result(root, "flash", "03", sample, source, config="commercial_v6_agent_review")
    planned = add_result(root, "flash", "04", sample, source, config="commercial_v7")
    request_path = planned / "request.json"
    request = json.loads(request_path.read_bytes())
    request["comparison"]["editing_mode"] = "vlm_planned"
    atomic_json(request_path, request)
    add_result(root, "flash", "05", SampleModel(id="direct-only", prompt="edit"), source, config="commercial_v7_e2e")
    add_result(root, "flash", "05", SampleModel(id="other", prompt="edit"), source)

    app = FastAPI()
    app.include_router(comparison_router(ResultCatalog(root, tmp_path / "benchmarks")))
    client = TestClient(app)
    catalog = client.get("/api/comparison/catalog").json()
    runs = catalog["sources"][0]["methods"][0]["runs"]
    assert {(r["id"], r["config_name"]): r["editing_mode"] for r in runs} == {
        ("01", "commercial_v4"): "direct_prompt",
        ("02", "commercial_v5_agent_once"): "vlm_planned",
        ("03", "commercial_v6_agent_review"): "vlm_planned",
        ("04", "commercial_v7"): "vlm_planned",
        ("05", "commercial_v7_e2e"): "direct_prompt",
        ("05", "default"): None,
    }

    route = "/api/comparison/view"
    columns = [{"pipeline": "flash", "editing_mode": mode} for mode in ("direct_prompt", "vlm_planned")]
    view = client.post(route, json={"source": source, "columns": columns, "only_common": True}).json()
    assert view["total"] == 1
    assert [[r["run_id"] for r in cell] for cell in view["rows"][0]["cells"]] == [["01"], ["04", "03", "02"]]
    columns = [{"pipeline": "flash"}]
    unfiltered = client.post(route, json={"source": source, "columns": columns}).json()
    assert unfiltered["total"] == 3
    filtered = client.post(route, json={
        "source": source, "columns": columns, "prompt_version": 7, "editing_mode": "vlm_planned",
    }).json()
    assert [[record["run_id"] for record in row["cells"][0]] for row in filtered["rows"]] == [["04"]]
    samples = client.get("/api/comparison/samples", params={
        "source": source, "prompt_version": 7, "editing_mode": "direct_prompt",
    }).json()["samples"]
    assert [row["label"] for row in samples] == ["direct-only"]
    other = next(row for row in unfiltered["rows"] if row["label"] == "other")
    assert other["cells"][0][0]["editing_mode"] is None
    columns[0]["editing_mode"] = "unsupported"
    assert client.post(route, json={"source": source, "columns": columns}).status_code == 422


def test_timing_summary_uses_latest_timed_result_per_sample(tmp_path: Path) -> None:
    root = tmp_path / "gen"
    first = SampleModel(id="1", prompt="first")
    second = SampleModel(id="2", prompt="second")
    add_result(root, "method_a", "001", first, "benchmark:test", generation_duration_seconds=2.0)
    add_result(root, "method_a", "003", first, "benchmark:test", config="cfg2", generation_duration_seconds=6.0)
    add_result(root, "method_a", "002", second, "benchmark:test", generation_duration_seconds=4.0)
    add_result(root, "method_b", "004", first, "benchmark:test", generation_duration_seconds=None)
    summary = ResultCatalog(root, tmp_path / "benchmarks").catalog()["timing_summary"]
    assert summary == [{
        "source": "benchmark:test",
        "benchmark": "test",
        "pipeline": "method_a",
        "sample_count": 2,
        "average_generation_seconds": 5.0,
    }]


def test_benchmark_default_columns_accept_a_wide_fixed_comparison(tmp_path: Path) -> None:
    root = tmp_path / "gen"
    benchmarks = tmp_path / "benchmarks"
    source = "benchmark:wide"
    columns = [{"pipeline": f"method_{i:02}", "config_name": "default"} for i in range(13)]
    for column in columns:
        add_result(root, column["pipeline"], "001", SampleModel(id="shared", prompt="edit"), source)
    atomic_json(benchmarks / "wide/.comparison/default-columns.json", {
        "columns": [*columns, {"pipeline": "missing", "config_name": "default"}],
    })
    app = FastAPI()
    app.include_router(comparison_router(ResultCatalog(root, benchmarks)))
    client = TestClient(app)
    catalog = client.get("/api/comparison/catalog").json()
    assert catalog["sources"][0]["default_columns"] == columns
    result = client.post("/api/comparison/view", json={"source": source, "columns": columns, "only_common": True})
    assert result.status_code == 200
    assert [cell[0]["pipeline"] for cell in result.json()["rows"][0]["cells"]] == [column["pipeline"] for column in columns]


def test_benchmark_ids_align_but_different_input_versions_are_flagged(tmp_path: Path) -> None:
    root = tmp_path / "gen"
    add_result(root, "a", "001", SampleModel(id="7", prompt="English"), "benchmark:test")
    add_result(root, "b", "002", SampleModel(id="7", prompt="中文"), "benchmark:test")
    view = ResultCatalog(root, tmp_path / "benchmarks").view({"source": "benchmark:test", "columns": [{"pipeline": "a"}, {"pipeline": "b"}]})
    assert view["total"] == 1
    assert view["rows"][0]["different_inputs"]


def test_explicit_subset_shares_same_photo_results_and_model_configs(tmp_path: Path) -> None:
    root = tmp_path / "output" / "gen"
    benchmarks = tmp_path / "benchmarks"
    parent, subset = benchmarks / "parent", benchmarks / "subset"
    for dataset, name, color in ((parent, "shared", "red"), (parent, "outside", "green"),
                                 (parent, "changed", "red"), (subset, "shared", "red"),
                                 (subset, "changed", "blue")):
        case = dataset / name
        case.mkdir(parents=True)
        Image.new("RGB", (8, 8), color).save(case / "source_image.png")
        Image.new("RGB", (8, 8), color).save(case / "target_image.png")
        atomic_json(case / "info.json", {"target_image": {"file": "target_image.png"}})
        sample = SampleModel(id=name, task_type="TI2I", prompt=dataset.name, input_images=[str(case / "source_image.png")])
        add_result(root, "flash", "first" if dataset == parent else "second", sample,
                   f"benchmark:{dataset.name}", config="v2" if dataset == parent else "v5")
    atomic_json(subset / ".comparison" / "subset.json", {"parent": "parent", "samples": ["shared", "changed"]})
    catalog = ResultCatalog(root, benchmarks)
    sources = {entry["id"]: entry for entry in catalog.catalog()["sources"]}
    assert sources["benchmark:parent"]["sample_count"] == 3
    assert sources["benchmark:subset"]["sample_count"] == 2
    assert all(entry["methods"][0]["configs"] == ["v2", "v5"] for entry in sources.values())
    assert len(catalog.records("benchmark:subset")) == 2
    for dataset in ("parent", "subset"):
        view = catalog.view({"source": f"benchmark:{dataset}", "only_common": True,
                             "columns": [{"pipeline": "flash", "config_name": config} for config in ("v2", "v5")]})
        assert view["total"] == 1
        row = view["rows"][0]
        assert row["case_id"] == f"benchmark:{dataset}:shared"
        assert row["gt_url"] == f"/files/benchmarks/{dataset}/shared/target_image.png"
        assert [items[0]["stored_source"] for items in row["cells"]] == ["benchmark:parent", "benchmark:subset"]
        assert not row["different_inputs"]


def test_legacy_inputs_missing_are_not_guessed_and_groups_do_not_rewrite_results(tmp_path: Path) -> None:
    root = tmp_path / "gen"
    sample = SampleModel(id="user-0001", task_type="TI2I", prompt="edit", input_images=[str(tmp_path / "missing.png")])
    a = add_result(root, "a", "001", sample, legacy=True)
    b = add_result(root, "b", "002", sample, legacy=True)
    catalog = ResultCatalog(root, tmp_path / "benchmarks")
    records = catalog.records("users")
    assert len({record["case_id"] for record in records}) == 2
    assert all(record["match_kind"] == "unresolved" for record in records)
    originals = [(path, path.read_bytes()) for directory in (a, b) for path in (directory / "result.json", directory / "request.json")]
    ids = [record["result_id"] for record in records]
    catalog.set_group(ids, "my sample")
    reloaded = ResultCatalog(root, tmp_path / "benchmarks")
    assert len(reloaded.samples("users")) == 1
    assert reloaded.samples("users")[0]["label"] == "my sample"
    assert all(path.read_bytes() == original for path, original in originals)
    reloaded.set_group(ids, None)
    assert len(reloaded.samples("users")) == 2
    with pytest.raises(ValueError):
        catalog.set_group(["../../outside"], "bad")


def test_comparison_routes_and_empty_catalog(tmp_path: Path) -> None:
    catalog = ResultCatalog(tmp_path / "gen", tmp_path / "benchmarks")
    app = FastAPI()
    app.include_router(comparison_router(catalog))
    with TestClient(app) as client:
        assert client.get("/compare").status_code == 200
        assert client.get("/api/comparison/catalog").json()["sources"] == []
        assert client.post("/api/comparison/view", json={"source": "users", "columns": []}).status_code == 422
        assert client.post("/api/comparison/group", json={"result_ids": ["bad"], "name": "x"}).status_code == 400


def test_comparison_gt_is_a_display_only_reference(tmp_path: Path) -> None:
    benchmarks = tmp_path / "benchmarks"
    root = tmp_path / "output" / "gen"
    for sample_id, has_gt in (("paired", True), ("unpaired", False)):
        case = benchmarks / "relight" / sample_id
        case.mkdir(parents=True)
        for name in ("source.png", "target.png"):
            Image.new("RGB", (10, 10)).save(case / name)
        atomic_json(case / "info.json", {"has_gt": has_gt, "target_image": {"file": "target.png"}})
        sample = SampleModel(id=sample_id, task_type="TI2I", input_images=[str(case / "source.png")])
        add_result(root, "method", "001", sample, "benchmark:relight")

    catalog = ResultCatalog(root, benchmarks)
    view = catalog.view({"source": "benchmark:relight", "columns": [{"pipeline": "method"}]})
    rows = {row["label"]: row for row in view["rows"]}
    assert rows["paired"]["gt_url"] == "/files/benchmarks/relight/paired/target.png"
    assert len(rows["paired"]["reference_urls"]) == 1
    assert "target.png" not in rows["paired"]["reference_urls"][0]
    assert rows["unpaired"]["gt_url"] is None


def test_comparison_thumbnail_caches_and_keeps_the_original(tmp_path: Path) -> None:
    benchmark_root = tmp_path / "benchmarks"
    benchmark_root.mkdir()
    photo = benchmark_root / "source photo.png"
    Image.new("RGBA", (960, 480), (100, 140, 180, 128)).save(photo)
    (tmp_path / "outside.png").write_bytes(photo.read_bytes())
    original = photo.read_bytes()
    app = FastAPI()
    app.include_router(comparison_router(ResultCatalog(tmp_path / "output" / "gen", benchmark_root)))
    with TestClient(app) as client:
        params = {"url": "/files/benchmarks/source%20photo.png"}
        response = client.get("/api/comparison/thumbnail", params=params)
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/webp"
        with Image.open(io.BytesIO(response.content)) as preview:
            assert preview.size == (384, 192)
            assert preview.getpixel((1, 1))[3] == 128
        cached = client.get("/api/comparison/thumbnail", params=params, headers={"If-None-Match": response.headers["etag"]})
        assert cached.status_code == 304 and not cached.content
        assert photo.read_bytes() == original
        assert client.get("/api/comparison/thumbnail", params={"url": "/files/benchmarks/../outside.png"}).status_code == 404
        Image.new("RGB", (800, 480), "red").save(photo)
        updated = client.get("/api/comparison/thumbnail", params=params, headers={"If-None-Match": response.headers["etag"]})
        assert updated.status_code == 200 and updated.headers["etag"] != response.headers["etag"]


def test_single_and_background_comparison_tasks_keep_dataset_case_ids(tmp_path: Path) -> None:
    root = tmp_path / "gen"
    image = tmp_path / "input.png"
    Image.new("RGB", (64, 64), "red").save(image)
    sample = SampleModel(id="same-id", task_type="Relighting", prompt="left", input_images=[str(image)])
    original_files = []
    for method, dataset, run in [
        ("ic_light_fc", "ic_light_official_fc", "001"),
        ("livelight", "ic_light_official_fc", "002"),
        ("ic_light_fc", "ic_light_official_fc", "003"),
        ("livelight", "relighting_direction_v1", "004"),
        ("livelight", "relighting_color_v1", "005"),
    ]:
        directory = add_result(root, method, run, sample, f"benchmark:{dataset}")
        original_files.extend((path, path.read_bytes()) for path in directory.glob("*.json"))
    add_result(root, "ic_light_fbc", "006", sample.model_copy(update={
        "task_type": "BackgroundRelighting", "input_images": [str(image), str(image)]}), "benchmark:ic_light_official_fbc")
    add_result(root, "livelight", "007", sample)
    add_result(root, "demo", "008", SampleModel(id="plain", prompt="ordinary"))
    catalog = ResultCatalog(root, tmp_path / "benchmarks")
    sources = catalog.catalog()["sources"]
    assert {source["id"] for source in sources} == {"task:ic-bench-single", "task:ic-light-background", "users"}
    relight = next(source for source in sources if source["id"] == "task:ic-bench-single")
    assert relight["label"] == "ic-bench-单图"
    assert relight["sample_count"] == 4
    assert {method["pipeline"] for method in relight["methods"]} == {"ic_light_fc", "livelight"}
    assert sum(subset["sample_count"] for subset in relight["subsets"]) == 4
    bg = next(source for source in sources if source["id"] == "task:ic-light-background")
    assert bg["label"] == "ic-light-背景重打光" and bg["sample_count"] == 1
    assert len(catalog.samples("task:relight")) == 5  # old API callers remain compatible
    assert len(catalog.samples("users")) == 1
    payload = {"source": "task:ic-bench-single", "columns": [{"pipeline": "ic_light_fc"}, {"pipeline": "livelight"}]}
    assert catalog.view(payload)["total"] == 4
    common = catalog.view({**payload, "only_common": True})
    assert common["total"] == 1
    assert common["rows"][0]["case_id"] == "benchmark:ic_light_official_fc:same-id"
    assert len(common["rows"][0]["cells"][0]) == 2
    assert common["rows"][0]["cells"][0][0]["run_id"] == "003"
    assert catalog.view({**payload, "subset_group": "ic_light"})["total"] == 1
    assert catalog.view({**payload, "subset": "benchmark:relighting_direction_v1"})["total"] == 1
    assert catalog.view({**payload, "page_size": 1, "page": 2})["page"] == 2
    assert len(catalog.samples("task:ic-bench-single", "ic_light")) == 1
    assert len(catalog.samples("task:ic-light-background")) == 1
    background = catalog.view({"source": "task:ic-light-background", "columns": [{"pipeline": "ic_light_fbc"}]})
    assert background["total"] == 1
    assert background["rows"][0]["source"] == "benchmark:ic_light_official_fbc"
    assert not any(subset["id"] == "benchmark:ic_light_official_fbc" for subset in relight["subsets"])
    assert len(catalog.samples("benchmark:ic_light_official_fc")) == 1
    assert all(path.read_bytes() == content for path, content in original_files)
    app = FastAPI()
    app.include_router(comparison_router(catalog))
    with TestClient(app) as client:
        response = client.get("/api/comparison/samples", params={"source": "task:ic-light-background", "subset": "benchmark:ic_light_official_fbc"})
        assert len(response.json()["samples"]) == 1
        response = client.post("/api/comparison/view", json={**payload, "subset_group": "relighting_color_v1"})
        assert response.json()["total"] == 1


def test_worker_persists_comparison_metadata_and_archived_references(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "")
    root = tmp_path / "gen"
    original = tmp_path / "upload.png"
    Image.new("RGB", (8, 8), "red").save(original)
    sample = prepare_sample(SampleModel(
        id="one", task_type="TI2I", prompt="an archived input", input_images=[str(original)],
        width=256, height=256, num_inference_steps=1,
    ), "users", root)
    original.unlink()
    output = root / "demo" / "users" / f"{sample.id}-20261019T140000"
    messages = queue.Queue()
    run_gpu_worker("demo-run", "cpu", [{
        "unit_id": "unit", "pipeline": "demo", "config_name": "test",
        "config": {"step_delay": 0}, "sample": sample.model_dump(),
        "output_dir": str(output), "benchmark": "users", "batch_started_at": "20261019T140000",
    }], threading.Lock(), threading.Event(), threading.Event(), messages)
    events = []
    while not messages.empty():
        events.append(messages.get()["type"])
    assert "unit_completed" in events
    assert "unit_failed" not in events
    result = json.loads((output / "result.json").read_text())
    assert result["schema_version"] == 2
    assert result["comparison"] == sample.comparison
    assert result["generation_duration_seconds"] >= 0
    assert (output / "request.json").is_file()
    assert (output / "config.yaml").is_file()
    records = ResultCatalog(root, tmp_path / "benchmarks").records("users")
    assert len(records) == 1
    assert records[0]["case_id"] == sample.comparison["case_id"]
    assert records[0]["reference_urls"][0].startswith("/files/output/gen/.cases/")
