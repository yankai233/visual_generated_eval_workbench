import hashlib
import json
import sys
from pathlib import Path

import pytest

from src.data.benchmark_loader import load_benchmark
from src.pipelines.base import BaseGenerationPipeline, GenerationRequest
from src.pipelines.livelight.pipeline import LiveLightPipeline, light_parameters
from src.pipelines.registry import discover_pipelines
from src.utils.paths import BENCHMARK_ROOT


def test_numeric_conditions_override_direction_selector():
    value = light_parameters({"light": {"color": [1, 0.7, 0.4]}}, {
        "ic_light": {"light_source": "Right Light"}, "relighting": {"u": 0.25}})
    assert value["u"] == 0.25
    assert value["v"] == 0.5
    assert value["color"] == [1, 0.7, 0.4]


def test_readiness_exposes_effective_lighting_defaults():
    status = LiveLightPipeline.inspect_config({"light": {
        "u": 0.8, "v": 0.15, "z_rel": 1.2, "intensity": 0.6, "color": [0.3, 0.6, 1.0]}})
    assert status["lighting_defaults"] == {
        "u": 0.8, "v": 0.15, "z_rel": 1.2, "intensity": 0.6, "color": [0.3, 0.6, 1.0]}


@pytest.mark.parametrize("change", [
    {"u": 1.1}, {"intensity": -1}, {"z_rel": 0}, {"v": float("nan")},
    {"color": [1, 0]}, {"color": [1, 0, float("inf")]}, {"unknown": 1},
])
def test_invalid_light_conditions_are_rejected(change):
    with pytest.raises(ValueError):
        light_parameters({}, {"relighting": change})


def test_discovery_and_unpaired_benchmark_provenance():
    pipeline = discover_pipelines()["livelight"]
    assert "LightGuidedRelighting" in pipeline.supported_tasks
    assert pipeline.default_num_inference_steps == 4
    assert pipeline.metadata()["requires_prompt"] is False
    assert BaseGenerationPipeline.metadata()["requires_prompt"] is True
    benchmarks = [("relighting_direction_v1", 24), ("relighting_color_v1", 18), ("relighting_intensity_v1", 18)]
    if any(not (BENCHMARK_ROOT / name).is_dir() for name, _ in benchmarks):
        pytest.skip("requires the external LiveLight benchmarks")
    for name, count in benchmarks:
        samples = load_benchmark(BENCHMARK_ROOT, name)
        assert len(samples) == count
        folder = BENCHMARK_ROOT / name
        provenance = json.loads((folder / "provenance/sources.json").read_text())
        assert provenance["manifest_sha256"] == hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
        for source in provenance["sources"]:
            assert source["prepared_sha256"] == hashlib.sha256((folder / source["prepared_file"]).read_bytes()).hexdigest()
        for sample in samples:
            assert sample.task_type == "LightGuidedRelighting"
            assert not sample.extra["has_ground_truth"]
            assert not sample.extra.get("target_image_path")
            assert sample.seed == 42
            assert sample.num_inference_steps == 4
            light_parameters({}, sample.extra)


def test_bridge_keeps_one_process_and_forwards_conditions(tmp_path, monkeypatch):
    script = tmp_path / "fake_worker.py"
    script.write_text('''import sys,json,os
from PIL import Image
n=0
for line in sys.stdin:
 m=json.loads(line)
 if m['type']=='initialize':
  r={'type':'ready','ok':True}
 else:
  n+=1
  q=m['request'];Image.new('RGB',(64,64),'white').save(q['output'])
  r={'type':'result','output':q['output'],'metadata':{'count':n,'pid':os.getpid(),'light':q['light']}}
 print('WORKBENCH_JSON '+json.dumps(r),flush=True)
''')
    monkeypatch.setattr(LiveLightPipeline, "bridge_script", script)
    config = {"external_python": sys.executable, "research_path": str(tmp_path),
              "checkpoint_dir": str(tmp_path), "ppd_root": str(tmp_path), "startup_timeout": 10}
    for key in LiveLightPipeline.required_files:
        target = tmp_path / key
        target.touch()
        config[key] = str(target)
    for name in ("reference_unet-110000.pth", "denoising_unet-110000.pth", "light_guider-110000.pth"):
        (tmp_path / name).touch()
    pipe = LiveLightPipeline.from_pretrained(config, "cuda:0")
    try:
        request = GenerationRequest(id="test", task_type="LightGuidedRelighting", prompt="description only",
            input_images=[tmp_path / "input.png"], width=64, height=64, num_inference_steps=4,
            extra={"relighting": {"u": 0.2}})
        first = pipe(request)
        request.extra = {"relighting": {"u": 0.8}}
        second = pipe(request)
        assert first.metadata["pid"] == second.metadata["pid"]
        assert [first.metadata["count"], second.metadata["count"]] == [1, 2]
        assert first.metadata["light"]["u"] == 0.2
        assert second.metadata["light"]["u"] == 0.8
        request.num_inference_steps = 28
        with pytest.raises(ValueError, match="timesteps"):
            pipe(request)
    finally:
        pipe.close()
    assert pipe._process.poll() is not None


def test_light_guided_task_is_distinct_and_validates_input_contract():
    from pydantic import ValidationError
    from src.data.schemas import SampleModel
    from src.data.benchmark_loader import TASK_TYPE_ALIASES
    from src.pipelines.ic_light_fc.pipeline import ICLightForegroundPipeline

    assert LiveLightPipeline.supported_tasks == ("LightGuidedRelighting",)
    assert "LightGuidedRelighting" not in ICLightForegroundPipeline.supported_tasks
    assert "Relighting" in ICLightForegroundPipeline.supported_tasks
    assert TASK_TYPE_ALIASES["light_guided_relighting"] == "LightGuidedRelighting"
    sample = dict(id="light", task_type="LightGuidedRelighting", input_images=["source.png"], width=512, height=512)
    assert SampleModel(**sample).task_type == "LightGuidedRelighting"
    for override in [{"input_images": []}, {"input_images": ["a", "b"]}, {"width": 513}]:
        with pytest.raises(ValidationError):
            SampleModel(**{**sample, **override})
