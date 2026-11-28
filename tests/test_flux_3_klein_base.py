import sys
from types import SimpleNamespace

from PIL import Image

from src.pipelines.base import GenerationRequest
from src.pipelines.flux_3_klein_base.pipeline import Flux3KleinBaseWorkbenchPipeline


class FakeGenerator:
    def __init__(self, **kwargs):
        pass

    def manual_seed(self, seed):
        return self


def test_native_edit_uses_padding_and_crop_instead_of_invalid_dimensions(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(Generator=FakeGenerator))
    path = tmp_path / "canvas.png"
    Image.new("RGB", (1600, 1068), "white").save(path)
    calls = []

    class NativeEditPipeline:
        config = {}

        def __call__(self, **kwargs):
            # Match the upstream contract: omitted size preserves reference_crop.
            assert "height" not in kwargs and "width" not in kwargs
            calls.append(kwargs)
            return [kwargs["image"].copy()]

    adapter = Flux3KleinBaseWorkbenchPipeline(NativeEditPipeline(), {}, "cpu")
    request = GenerationRequest(id="chair", task_type="TI2I", prompt="Follow canvas instructions.",
        input_images=[path], width=1600, height=1068, seed=42)
    result = adapter(request)
    assert request.width == 1600 and request.height == 1068
    assert calls[0]["image"].size == (1600, 1068)
    assert result.images[0].size == (1600, 1068)
    assert result.metadata["requested_size"] == [1600, 1068]
    assert result.metadata["output_sizes"] == [[1600, 1068]]


def test_explicit_resizing_is_not_replaced_with_reference_size(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(Generator=FakeGenerator))
    path = tmp_path / "canvas.png"
    Image.new("RGB", (1600, 1068)).save(path)
    adapter = Flux3KleinBaseWorkbenchPipeline(SimpleNamespace(config={}), {}, "cpu")
    kwargs = adapter._build_kwargs(GenerationRequest(id="resize", task_type="TI2I", prompt="Edit",
        input_images=[path], width=512, height=512, seed=42), None, None)
    assert (kwargs["width"], kwargs["height"]) == (512, 512)
