from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.data.benchmark_loader import list_benchmarks, load_benchmark
from src.pipelines.base import GenerationRequest
from src.pipelines.ic_light.pipeline import ICLightAutoPipeline


def test_auto_routes_both_tasks_reuses_model_and_closes_before_switch(monkeypatch):
    events = []
    class Backend:
        def __init__(self, mode): self.mode = mode
        def __call__(self, request, **kwargs):
            events.append((self.mode, request))
            return SimpleNamespace(images=[], metadata={"mode": self.mode})
        def close(self): events.append(("close", self.mode))
    for mode, name in [("fc", "ICLightForegroundPipeline"), ("fbc", "ICLightBackgroundPipeline")]:
        def create(config, device, mode=mode):
            events.append(("load", mode, config, device))
            return Backend(mode)
        monkeypatch.setattr(f"src.pipelines.ic_light.pipeline.{name}.from_pretrained", create)
    pipeline = ICLightAutoPipeline({"checkpoint_fc": "fc", "checkpoint_fbc": "fbc"}, "cuda:0")
    fc = GenerationRequest("one", "Relighting", "left", input_images=[Path("a")])
    pipeline(fc); pipeline(fc)
    bg = replace(fc, task_type="BackgroundRelighting", input_images=[Path("a"), Path("b")],
                 extra={"ic_light": {"light_source": "Left Light"}})
    result = pipeline(bg)
    assert [event[:2] for event in events if event[0] in {"load", "close"}] == [("load", "fc"), ("close", "fc"), ("load", "fbc")]
    assert result.metadata["auto_selected_model"] == "fbc"
    assert events[-1][1].input_images == [Path("a"), Path("b")]
    assert events[-1][1].extra["ic_light"]["light_source"] == "Use Background Image"
    assert bg.extra["ic_light"]["light_source"] == "Left Light"
    with pytest.raises(ValueError): pipeline(replace(bg, input_images=[Path("a")]))
    pipeline.close()


def test_retired_benchmark_is_not_selectable_but_history_remains_readable(tmp_path):
    import json
    from PIL import Image
    directory = tmp_path / "old"
    directory.mkdir()
    Image.new("RGB", (64, 64)).save(directory / "input.png")
    (directory / "manifest.json").write_text(json.dumps({"samples": [{"id": "a", "task_type": "Relighting", "input_images": ["input.png"], "width": 64, "height": 64}]}))
    assert len(list_benchmarks(tmp_path)) == 1
    (directory / ".retired").touch()
    assert list_benchmarks(tmp_path) == []
    assert load_benchmark(tmp_path, "old")[0].id == "a"
