from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest
from PIL import Image

from src.pipelines.base import GenerationRequest
from src.pipelines.flux_3_klein.pipeline import Flux3KleinWorkbenchPipeline


class FakeGenerator:
    def __init__(self, device: str) -> None:
        self.device = device

    def manual_seed(self, seed: int):
        self.seed = seed
        return self


def test_flux3_klein_metadata_uses_distilled_defaults() -> None:
    metadata = Flux3KleinWorkbenchPipeline.metadata()
    assert metadata["group"] == "FLUX"
    assert metadata["default_num_inference_steps"] == 16
    assert metadata["supported_tasks"] == ["T2I", "TI2I", "MultiReference", "CanvasEdit"]
    assert metadata["max_reference_images"] == 10
    assert Flux3KleinWorkbenchPipeline.modular_component_load_kwargs({}) == {
        "fix_mistral_regex": {"tokenizer": True}
    }


def test_flux3_klein_does_not_send_cfg_inputs(monkeypatch) -> None:
    monkeypatch.setitem(
        sys.modules,
        "torch",
        SimpleNamespace(seed=lambda: 7, Generator=FakeGenerator),
    )
    adapter = Flux3KleinWorkbenchPipeline(
        SimpleNamespace(config={}),
        {"guidance_scale": 9.0},
        "cuda:0",
    )
    kwargs = adapter._build_kwargs(
        GenerationRequest(
            id="distilled",
            task_type="T2I",
            prompt="test",
            negative_prompt="must not be forwarded",
            seed=42,
            num_inference_steps=16,
        ),
        None,
        None,
    )
    assert "guidance_scale" not in kwargs
    assert "negative_prompt" not in kwargs
    assert kwargs["num_inference_steps"] == 16


def test_flux3_canvas_keeps_two_images_and_records_expanded_prompt(monkeypatch, tmp_path) -> None:
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(seed=lambda: 7, Generator=FakeGenerator))
    paths = [tmp_path / name for name in ("source.png", "annotated.png")]
    for index, path in enumerate(paths):
        Image.new("RGB", (64, 64), (index * 255, 0, 0)).save(path)
    calls = []

    class FakePipeline:
        config = {}

        def __call__(self, **kwargs):
            calls.append(kwargs)
            return {"images": [Image.new("RGB", (64, 64))], "prompt": "Expanded canvas edit."}

    adapter = Flux3KleinWorkbenchPipeline(FakePipeline(), {"prompt_upsampling": True}, "cuda:0")
    result = adapter(GenerationRequest(
        id="canvas", task_type="CanvasEdit", prompt="Follow the second image.",
        input_images=paths, extra={"evaluation_instruction": "MUST NOT LEAK"},
    ))
    assert len(result.images) == 1
    assert result.metadata["expanded_prompt"] == "Expanded canvas edit."
    assert result.metadata["canvas_protocol"] == "source-and-annotated-v1"
    assert calls[0]["image"][0].getpixel((0, 0)) != calls[0]["image"][1].getpixel((0, 0))
    assert "MUST NOT LEAK" not in calls[0]["prompt"]
    assert "boxes" not in calls[0]


def test_flux3_explicit_boxes_require_upsampler_and_reach_pipeline(monkeypatch) -> None:
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(seed=lambda: 7, Generator=FakeGenerator))
    boxes = [{"id": "cat", "from": "ref_image_0", "src_bbox": [.3, .1, .8, .4],
              "tgt_bbox": [.3, .6, .8, .9], "desc": "ginger cat"}]
    request = GenerationRequest(id="layout", task_type="TI2I", prompt="Move cat.", extra={"flux3_boxes": boxes})
    adapter = Flux3KleinWorkbenchPipeline(SimpleNamespace(config={}), {}, "cuda:0")
    with pytest.raises(ValueError, match="prompt_upsampling"):
        adapter._build_kwargs(request, None, None)
    adapter.config["prompt_upsampling"] = True
    assert adapter._build_kwargs(request, None, None)["boxes"] == boxes
