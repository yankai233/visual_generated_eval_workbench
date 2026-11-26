from __future__ import annotations

from contextlib import nullcontext
from enum import Enum
from types import SimpleNamespace

import numpy as np
from PIL import Image
import pytest

from src.data.benchmark_loader import load_benchmark
from src.data.schemas import SampleModel
from src.pipelines.base import GenerationRequest
from src.pipelines.ic_light_bridge import ICLightBridge
from src.pipelines.ic_light_fc.pipeline import ICLightForegroundPipeline
from src.pipelines.ic_light_fbc.pipeline import ICLightBackgroundPipeline
from src.pipelines.registry import discover_pipelines
from src.utils.paths import BENCHMARK_ROOT


@pytest.mark.parametrize('task,count', [('Relighting', 1), ('BackgroundRelighting', 2)])
def test_relighting_requires_ordered_input_count_and_64_grid(task, count):
    fields = dict(id='relight', task_type=task, input_images=['a.png'] * count, width=512, height=640)
    assert len(SampleModel(**fields).input_images) == count
    for wrong in [0, count + 1]:
        with pytest.raises(ValueError):
            SampleModel(**{**fields, 'input_images': ['a.png'] * wrong})
    with pytest.raises(ValueError, match='64'):
        SampleModel(**{**fields, 'width': 513})


def test_ic_light_plugins_discover_without_loading_torch_models():
    registry = discover_pipelines()
    assert registry['ic_light_fc'] is ICLightForegroundPipeline
    assert registry['ic_light_fbc'] is ICLightBackgroundPipeline
    assert ICLightBackgroundPipeline.metadata()['max_reference_images'] == 2
    assert ICLightForegroundPipeline.metadata()['supports_cpu_offload'] is False


@pytest.mark.parametrize('cls,task,count', [
    (ICLightForegroundPipeline, 'Relighting', 1),
    (ICLightBackgroundPipeline, 'BackgroundRelighting', 2),
])
def test_adapter_preserves_input_order_settings_and_temporary_image_lifetime(tmp_path, cls, task, count):
    instance = object.__new__(cls)
    instance.config = {}
    sent = []
    instance._send = sent.append
    def receive(*args, **kwargs):
        output = sent[0]['request']['output']
        Image.new('RGB', (64, 64), (40, 70, 120)).save(output)
        return {'output': output, 'metadata': {'mode': instance.mode}}
    instance._receive = receive
    inputs = [tmp_path / f'{i}.png' for i in range(count)]
    request = GenerationRequest('test', task, 'left light', input_images=inputs,
                                negative_prompt='blur', width=512, height=640, seed=12,
                                extra={'ic_light': {'light_source': 'Right Light'}})
    result = instance(request)
    payload = sent[0]['request']
    assert payload['input_images'] == list(map(str, inputs))
    assert payload['negative_prompt'] == 'blur'
    assert payload['extra']['ic_light']['light_source'] == 'Right Light'
    assert result.images[0].getpixel((0, 0)) == (40, 70, 120)
    assert not __import__('pathlib').Path(payload['output']).exists()


def make_bridge(tmp_path, mode, monkeypatch):
    class Sources(Enum):
        NONE = 'None'
        LEFT = 'Left Light'
        BG = 'Use Background Image'
    calls, messages = [], []
    scheduler = SimpleNamespace(step=lambda *a, **kw: 'unchanged')
    pixels = np.full((64, 64, 3), 100, dtype=np.uint8)
    def call(kind, *args):
        calls.append((kind, args))
        assert scheduler.step() == 'unchanged'
        assert scheduler.step() == 'unchanged'
        if mode == 'fc':
            return (args[0], [pixels]) if kind == 'process_relight' else [pixels]
        return [pixels, args[0], args[1]] if kind == 'process_relight' else ([pixels.astype(float) / 255], [])
    backend = SimpleNamespace(BGSource=Sources, t2i_pipe=SimpleNamespace(scheduler=scheduler),
                              process_relight=lambda *a: call('process_relight', *a),
                              process=lambda *a: call('process', *a), checkpoint_load_report={})
    bridge = object.__new__(ICLightBridge)
    bridge.config = {'checkpoint': 'test.safetensors', 'inference': {'highres_scale': 1.0}}
    bridge.mode, bridge.backend = mode, backend
    bridge.torch = SimpleNamespace(inference_mode=nullcontext, __version__='test',
                                   cuda=SimpleNamespace(synchronize=lambda: None, empty_cache=lambda: None))
    monkeypatch.setattr('src.pipelines.ic_light_bridge.emit', messages.append)
    inputs = []
    for index in range(2 if mode == 'fbc' else 1):
        path = tmp_path / f'input{index}.png'
        Image.new('RGB', (64, 64), (index * 100, 40, 60)).save(path)
        inputs.append(str(path))
    request = {'id': 'test', 'input_images': inputs, 'width': 64, 'height': 64,
               'num_inference_steps': 1, 'seed': 5, 'prompt': '中文指令',
               'output': str(tmp_path / 'out.png'),
               'extra': {'prompts': {'zh': '中文指令', 'en': 'English instruction'},
                         'ic_light': {'prompt_en': 'English instruction'}}}
    return bridge, request, calls, messages


def test_fbc_bridge_keeps_foreground_then_background_and_excludes_preview_outputs(tmp_path, monkeypatch):
    bridge, request, calls, messages = make_bridge(tmp_path, 'fbc', monkeypatch)
    original = bridge.backend.t2i_pipe.scheduler.step
    result = bridge.generate(request)
    assert calls[0][0] == 'process_relight'
    args = calls[0][1]
    assert args[0][0, 0, 0] == 0 and args[1][0, 0, 0] == 100
    assert args[2] == 'English instruction'
    assert args[-1] == 'Use Background Image'
    assert result['metadata']['input_roles'] == ['foreground', 'background']
    assert result['metadata']['denoising_updates'] == 2
    assert bridge.backend.t2i_pipe.scheduler.step is original
    assert messages[-1] == {'type': 'progress', 'step': 2, 'total': 2}


def test_real_scene_bridge_bypasses_matting_and_respects_custom_prompt(tmp_path, monkeypatch):
    bridge, request, calls, _ = make_bridge(tmp_path, 'fc', monkeypatch)
    request['extra']['ic_light'].update(remove_background=False, light_source='Left Light')
    request['prompt'] = 'user changed the prompt'
    result = bridge.generate(request)
    assert calls[0][0] == 'process'
    assert calls[0][1][1] == 'user changed the prompt'
    assert calls[0][1][-1] == 'Left Light'
    assert result['metadata']['remove_background'] is False


def test_official_benchmarks_are_complete_and_reference_outputs_are_display_only():
    if any(not (BENCHMARK_ROOT / name).is_dir() for name in ('ic_light_official_fc', 'ic_light_official_fbc')):
        pytest.skip("requires the external IC-Light benchmarks")
    fc = load_benchmark(BENCHMARK_ROOT, 'ic_light_official_fc')
    fbc = load_benchmark(BENCHMARK_ROOT, 'ic_light_official_fbc')
    assert len(fc) == 16 and len(fbc) == 5
    assert fbc[0].input_images[0].endswith('foreground/i3.png')
    assert fbc[0].input_images[1].endswith('background/7.webp')
    assert fbc[1].extra['ic_light']['light_source'] == 'Use Flipped Background Image'
    for sample in fc + fbc:
        assert sample.extra['has_ground_truth'] is False
        assert all('/reference/' not in path for path in sample.input_images)
