from __future__ import annotations

import io
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageChops
from pydantic import ValidationError

from src.data.canvas import CanvasInstruction, canvas_baseline_prompt, render_canvas
from src.data.benchmark_loader import load_benchmark
from src.data.sample_identity import input_identity
from src.data.schemas import SampleModel
from src.utils.paths import BENCHMARK_ROOT
from src.web.server import create_app


def instruction():
    return {"version": 1, "width": 160, "height": 128, "annotations": [
        {"type": "ellipse", "points": [[.1, .2], [.4, .8]], "color": "#ef4444"},
        {"type": "arrow", "points": [[.4, .5], [.8, .5]], "color": "#2563eb"},
        {"type": "text", "points": [[.1, .01]], "text": "右手 / hand", "font_size": .08},
    ]}


@pytest.mark.parametrize("mutate", [
    lambda c: c.update(annotations=[]),
    lambda c: c["annotations"][0].update(points=[[float('nan'), .2], [.4, .8]]),
    lambda c: c["annotations"][0].update(points=[[-.1, .2], [.4, .8]]),
    lambda c: c["annotations"][0].update(points=[[.1, .2], [.1, .8]]),
    lambda c: c["annotations"][1].update(points=[[.5, .5]]),
    lambda c: c.update(annotations=[{"type": "text", "points": [[.1, .1]], "text": "only text"}]),
])
def test_reject_invalid_canvas_geometry(mutate):
    value = instruction(); mutate(value)
    with pytest.raises(ValidationError):
        CanvasInstruction.model_validate(value)


def test_render_preserves_source_and_unmarked_pixels(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (160, 128), "#708070").save(source)
    original = source.read_bytes()
    annotated, layer = render_canvas(source, CanvasInstruction.model_validate(instruction()))
    assert source.read_bytes() == original
    assert annotated.getpixel((159, 127)) == (112, 128, 112)
    assert layer.getpixel((159, 127))[3] == 0
    assert ImageChops.difference(annotated, Image.open(source)).getbbox()
    changed = instruction(); changed["width"] = 161
    with pytest.raises(ValueError, match="尺寸"):
        render_canvas(source, CanvasInstruction.model_validate(changed))


def test_all_five_pilot_cases_have_reproducible_canvas_and_identity():
    samples = load_benchmark(BENCHMARK_ROOT, "canvas_multi_object_v1", "en")
    assert len(samples) == 5
    for sample in samples:
        assert sample.task_type == "CanvasEdit"
        assert sample.prompt == "Edit the image following the canvas instructions in the second image."
        assert sample.extra["canvas_input_mode"] == "canvas_instruction"
        assert sample.extra["evaluation_instruction"]["zh"]
        assert len(sample.input_images) == 2
        assert sample.extra["has_ground_truth"] is False
        assert len(sample.extra["objects"]) >= 2
        assert len(sample.extra["evaluation_focus"]) >= 4
        document = CanvasInstruction.model_validate(sample.extra["canvas"])
        rendered, layer = render_canvas(Path(sample.input_images[0]), document)
        with Image.open(sample.input_images[1]) as annotated:
            assert ImageChops.difference(annotated.convert("RGB"), rendered).getbbox() is None
        assert layer.getbbox() is not None
        identity = input_identity(sample.model_dump())
        assert len(identity["reference_hashes"]) == 2
        assert identity["reference_hashes"][0] != identity["reference_hashes"][1]


def test_upload_render_submit_and_path_boundary(tmp_path, monkeypatch):
    monkeypatch.setattr("src.web.server.GEN_OUTPUT_ROOT", tmp_path / "gen")
    app = create_app(); submitted = {}
    app.state.job_manager.submit = lambda **kwargs: (submitted.update(kwargs) or SimpleNamespace(snapshot=lambda: {"id": "canvas-test", "results": []}))
    buffer = io.BytesIO(); Image.new("RGB", (160, 128), "#708070").save(buffer, "PNG")
    with TestClient(app) as client:
        uploaded = client.post("/api/uploads", files={"file": ("source.png", buffer.getvalue(), "image/png")}).json()
        rendered = client.post("/api/canvas/render", json={"source_path": uploaded["path"], "canvas": instruction()})
        assert rendered.status_code == 200
        paths = rendered.json()["input_images"]
        assert paths[0] == uploaded["path"] and len(paths) == 2
        assert client.get(rendered.json()["annotated_url"]).status_code == 200
        assert client.get(rendered.json()["layer_url"]).status_code == 200
        response = client.post("/api/jobs", json={
            "input_mode": "custom", "custom_samples": [{"id": "canvas-user", "task_type": "CanvasEdit", "prompt": "", "input_images": paths, "extra": {"canvas": instruction()}}],
            "pipelines": [{"pipeline": "demo", "config_name": "default", "gpu_ids": ["cpu"]}],
        })
        assert response.status_code == 201, response.text
        sample = submitted["samples"][0]
        assert sample.task_type == "CanvasEdit" and sample.prompt == ""
        assert len(sample.input_images) == 2
        assert sample.extra["canvas"]["annotations"][2]["text"] == "右手 / hand"
        assert all(Path(path).is_file() for path in sample.input_images)
        for path in ["../README.md", "/etc/passwd", "gen/not-uploaded.png"]:
            assert client.post("/api/canvas/render", json={"source_path": path, "canvas": instruction()}).status_code == 400
        bad_size = instruction(); bad_size["width"] = 200
        assert client.post("/api/canvas/render", json={"source_path": uploaded["path"], "canvas": bad_size}).status_code == 400
        invalid = {"id": "bad", "task_type": "CanvasEdit", "input_images": [paths[0]], "extra": {"canvas": instruction()}}
        with pytest.raises(ValidationError):
            SampleModel.model_validate(invalid)


def test_canvas_baseline_passes_both_images_and_resolved_instruction(tmp_path):
    pytest.importorskip("torch")
    from src.pipelines.base import GenerationRequest
    from src.pipelines.qwen_image_edit_2511.pipeline import QwenImageEdit2511WorkbenchPipeline
    class FakeEdit:
        def __call__(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(images=[Image.new("RGB", (64, 64))])
    source = tmp_path / "source.png"; annotated = tmp_path / "annotated.png"
    Image.new("RGB", (64, 64), "white").save(source)
    Image.new("RGB", (64, 64), "red").save(annotated)
    fake = FakeEdit(); pipe = QwenImageEdit2511WorkbenchPipeline(fake, {}, "cpu")
    request = GenerationRequest(id="case", task_type="CanvasEdit", prompt="右手拿鸭子", input_images=[source, annotated], seed=42)
    result = pipe(request)
    assert len(fake.kwargs["image"]) == 2
    assert fake.kwargs["image"][0].getpixel((0, 0)) == (255, 255, 255)
    assert fake.kwargs["image"][1].getpixel((0, 0)) == (255, 0, 0)
    assert fake.kwargs["prompt"] == canvas_baseline_prompt("右手拿鸭子")
    assert result.metadata["effective_prompt"] == fake.kwargs["prompt"]
    assert result.metadata["canvas_protocol"] == "source-and-annotated-v1"


def test_canvas_benchmark_sends_only_brief_instruction_without_evaluation_notes():
    pytest.importorskip("torch")
    from src.pipelines.base import GenerationRequest
    from src.pipelines.qwen_image_2_1.pipeline import QwenImage21WorkbenchPipeline
    class FakeEdit:
        def __call__(self, **kwargs):
            self.kwargs = kwargs
            return SimpleNamespace(images=[Image.new("RGB", (64, 64))])
    assert canvas_baseline_prompt("") == ""
    assert canvas_baseline_prompt("  \n ") == ""
    assert canvas_baseline_prompt("  遵从第二幅图的画布指令进行编辑  ") == "遵从第二幅图的画布指令进行编辑"
    for language in ["zh", "en"]:
        expected = "遵从第二幅图的画布指令进行编辑" if language == "zh" else "Edit the image following the canvas instructions in the second image."
        for sample in load_benchmark(BENCHMARK_ROOT, "canvas_multi_object_v1", language):
            fake = FakeEdit()
            pipeline = QwenImage21WorkbenchPipeline(fake, {}, "cpu")
            request = GenerationRequest(id=sample.id, task_type=sample.task_type, prompt=sample.prompt,
                                        input_images=[Path(path) for path in sample.input_images], extra=sample.extra, seed=42)
            result = pipeline(request)
            assert fake.kwargs["prompt"] == expected
            assert len(fake.kwargs["image"]) == 2
            assert "evaluation_instruction" not in fake.kwargs
            assert "evaluation_focus" not in fake.kwargs
            assert result.metadata["effective_prompt"] == expected


def test_benchmark_job_uses_brief_instruction_for_all_cases(tmp_path, monkeypatch):
    monkeypatch.setattr("src.web.server.GEN_OUTPUT_ROOT", tmp_path / "gen")
    app = create_app(); submitted = {}
    app.state.job_manager.submit = lambda **kwargs: (submitted.update(kwargs) or SimpleNamespace(snapshot=lambda: {"id": "canvas-no-text", "results": []}))
    with TestClient(app) as client:
        response = client.post("/api/jobs", json={
            "input_mode": "benchmark", "save_images": False,
            "benchmarks": [{"name": "canvas_multi_object_v1", "language": "zh"}],
            "pipelines": [{"pipeline": "demo", "config_name": "default", "gpu_ids": ["cpu"]}],
        })
        assert response.status_code == 201, response.text
        assert len(submitted["samples"]) == 5
        for sample in submitted["samples"]:
            assert sample.prompt == "遵从第二幅图的画布指令进行编辑" and sample.negative_prompt == ""
            assert sample.extra["evaluation_instruction"]["zh"]


def test_selected_fonts_change_rendered_text_and_roundtrip_through_api(tmp_path):
    source = tmp_path / "source.png"
    Image.new("RGB", (640, 256), "#cddbd3").save(source)
    canvas = {"version": 1, "width": 640, "height": 256, "annotations": [
        {"type": "rect", "points": [[.01, .02], [.05, .08]]},
        {"type": "text", "points": [[.1, .3]], "text": "猫和狗 → swap", "font_size": .1},
    ]}
    appearances = set()
    with TestClient(create_app()) as client:
        uploaded = client.post("/api/uploads", files={"file": ("source.png", source.read_bytes(), "image/png")}).json()
        for family in ["default", "sans", "serif", "handwriting", "mono"]:
            canvas["annotations"][1]["font_family"] = family
            validated = CanvasInstruction.model_validate(canvas)
            _, layer = render_canvas(source, validated)
            appearances.add(layer.tobytes())
            assert layer.crop((50, 60, 600, 200)).getbbox() is not None
            response = client.post("/api/canvas/render", json={"source_path": uploaded["path"], "canvas": canvas})
            assert response.status_code == 200, response.text
            assert client.get(response.json()["annotated_url"]).status_code == 200
        assert len(appearances) == 5
        canvas["annotations"][1]["font_family"] = "../../arbitrary-font.ttf"
        assert client.post("/api/canvas/render", json={"source_path": uploaded["path"], "canvas": canvas}).status_code == 422
