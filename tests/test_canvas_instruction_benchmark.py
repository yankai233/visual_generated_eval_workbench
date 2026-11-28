from collections import Counter
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from scripts.build_canvas_instruction_benchmark import composite_vibe
from src.data.benchmark_loader import load_benchmark
from src.utils.paths import BENCHMARK_ROOT
from src.web.server import create_app


NAME = "canvas_instruction_edit"
ROOT = BENCHMARK_ROOT / NAME
requires_vibe_benchmark = pytest.mark.skipif(not ROOT.is_dir(), reason="requires the external VibeEdit / VibeBench data")


@requires_vibe_benchmark
def test_exact_scope_assets_and_unmodified_vibe_prompts():
    samples = load_benchmark(BENCHMARK_ROOT, NAME, "en")
    assert len(samples) == 427
    assert Counter(sample.extra["subset"] for sample in samples) == {
        "vibeedit_showcase": 27, "vibebench_level1": 400,
    }
    expected = {}
    for task in ("Addition", "Removal", "Replacement", "Translation"):
        rows = json.loads((ROOT / "provenance/vibebench" / f"{task}.json").read_text())
        assert len(rows) == 100
        expected.update({f"vibebench-{row['id']}": row["text_prompt"]["input_prompt"] for row in rows})
    actual = {s.id: s.prompt for s in samples if s.extra["subset"] == "vibebench_level1"}
    assert actual == expected
    for sample in samples:
        assert sample.task_type == "TI2I" and len(sample.input_images) == 1
        assert not sample.extra["has_ground_truth"]
        with Image.open(sample.input_images[0]) as image:
            assert image.size == (sample.width, sample.height)
            image.verify()
        for asset in sample.extra["preview_images"]:
            with Image.open(ROOT / asset["path"]) as image:
                image.verify()
        if sample.id in expected:
            assert sample.extra["level"] == 1
            assert max(sample.width, sample.height) <= 1500
        else:
            assert Path(sample.input_images[0]).name == "canvas.webp"
            assert (ROOT / sample.extra["reference_output_path"]).resolve() not in map(Path, sample.input_images)


def test_alpha_layer_is_composited_and_missing_layer_fails(tmp_path):
    source = tmp_path / "source.png"
    layer = tmp_path / "layer.png"
    Image.new("RGB", (80, 64), "blue").save(source)
    marks = Image.new("RGBA", (80, 64))
    marks.putpixel((20, 20), (255, 0, 0, 255))
    marks.save(layer)
    result = composite_vibe(source, layer)
    assert result.getpixel((20, 20)) == (255, 0, 0)
    assert result.getpixel((0, 0)) == (0, 0, 255)
    with pytest.raises(FileNotFoundError):
        composite_vibe(source, tmp_path / "missing.png")


@requires_vibe_benchmark
def test_preview_outputs_are_served_but_never_submitted_as_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr("src.web.server.GEN_OUTPUT_ROOT", tmp_path / "gen")
    app = create_app()
    submitted = {}
    app.state.job_manager.submit = lambda **kwargs: (
        submitted.update(kwargs) or SimpleNamespace(snapshot=lambda: {"id": "test", "results": []})
    )
    with TestClient(app) as client:
        response = client.get(f"/api/benchmarks/{NAME}/samples")
        assert response.status_code == 200, response.text
        samples = response.json()["samples"]
        assert len(samples) == 427
        chair = samples[0]
        assert len(chair["input_image_urls"]) == 1
        assert len(chair["preview_images"]) == 3
        assert "非 GT" in chair["preview_images"][1]["label"]
        for sample in [chair, samples[27]]:
            for asset in sample["preview_images"]:
                assert client.get(asset["url"]).status_code == 200
                assert client.get(asset["thumbnail_url"]).status_code == 200
        response = client.post("/api/jobs", json={
            "input_mode": "benchmark", "save_images": False,
            "benchmarks": [{"name": NAME, "sample_ids": [chair["id"], samples[27]["id"]]}],
            "pipelines": [{"pipeline": "demo", "config_name": "default", "gpu_ids": ["cpu"]}],
        })
        assert response.status_code == 201, response.text
        assert [Path(s.input_images[0]).name for s in submitted["samples"]] == ["canvas.webp", "annotated.png"]
        assert all(len(s.input_images) == 1 for s in submitted["samples"])


def test_preview_path_cannot_escape_benchmark(tmp_path, monkeypatch):
    benchmark = tmp_path / "case"
    benchmark.mkdir()
    Image.new("RGB", (64, 64)).save(benchmark / "input.png")
    Image.new("RGB", (64, 64)).save(tmp_path / "outside.png")
    (benchmark / "manifest.json").write_text(json.dumps([{
        "id": "one", "task_type": "TI2I", "input_images": ["input.png"],
        "extra": {"preview_images": [{"path": "../outside.png", "label": "outside"}]},
    }]))
    monkeypatch.setattr("src.web.server.BENCHMARK_ROOT", tmp_path)
    with TestClient(create_app()) as client:
        assert client.get("/api/benchmarks/case/samples").status_code == 400
