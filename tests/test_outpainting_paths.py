import json
from pathlib import Path

import pytest

from src.data.benchmark_loader import BenchmarkError, load_benchmark
from src.utils import paths
from src.utils.config_io import read_config, write_config


def test_portable_config_preserves_saved_tokens(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, 'OUTPAINTING_ROOT', tmp_path / 'moved project')
    monkeypatch.setattr(paths, 'OUTPAINTING_MODEL_ROOT', tmp_path / 'weights')
    monkeypatch.setattr(paths, 'OUTPAINTING_PYTHON', tmp_path / 'env/bin/python')
    yaml = ('research_path: ${OUTPAINTING_ROOT}/research/ProOut/ProOut\n'
            'base_model: ${OUTPAINTING_MODEL_ROOT}/stable-diffusion-v1.5-inpainting\n'
            'external_python: ${OUTPAINTING_PYTHON}\n'
            'prompt: "Keep ${OUTPAINTING_ROOT} literal in prose"\n')
    write_config(tmp_path / 'configs', 'outpainting_proout', 'default', yaml)
    content, config = read_config(tmp_path / 'configs', 'outpainting_proout', 'default')
    assert content == yaml
    assert config['research_path'] == str(tmp_path / 'moved project/research/ProOut/ProOut')
    assert config['base_model'] == str(tmp_path / 'weights/stable-diffusion-v1.5-inpainting')
    assert config['external_python'] == str(tmp_path / 'env/bin/python')
    assert config['prompt'] == 'Keep ${OUTPAINTING_ROOT} literal in prose'


def test_external_benchmark_after_move_and_from_other_cwd(tmp_path, monkeypatch):
    project = tmp_path / 'moved project'
    benchmark = project / 'benchmark/Wikiart_bench'
    benchmark.mkdir(parents=True)
    (benchmark / 'input.png').write_bytes(b'image')
    (benchmark / 'target.png').write_bytes(b'image')
    manifest = benchmark / 'image_info.jsonl'
    row = {'id': 0, 'input_image_path': 'input.png',
           'target_image_info': {'image_path': 'target.png', 'prompt': 'painting', 'width': 64, 'height': 64},
           'evaluation_image_info': {'evaluation_known_box': [16, 16, 48, 48]}}
    manifest.write_text(json.dumps(row) + '\n')
    descriptor = tmp_path / 'assets/outpainting_wikiart'
    descriptor.mkdir(parents=True)
    (descriptor / 'outpainting-source.json').write_text(json.dumps({
        'manifest': '${OUTPAINTING_ROOT}/benchmark/Wikiart_bench/image_info.jsonl',
        'allowed_root': '${OUTPAINTING_ROOT}/benchmark',
    }))
    monkeypatch.setattr(paths, 'OUTPAINTING_ROOT', project)
    monkeypatch.chdir(tmp_path)
    sample = load_benchmark(descriptor.parent, descriptor.name)[0]
    assert sample.input_images == [str(benchmark / 'input.png')]
    assert sample.extra['target_image_path'] == str(benchmark / 'target.png')
    row['target_image_info']['image_path'] = str(tmp_path / 'outside.png')
    manifest.write_text(json.dumps(row) + '\n')
    with pytest.raises(BenchmarkError):
        load_benchmark(descriptor.parent, descriptor.name)


def test_metadata_only_checkpoint_is_not_ready(tmp_path):
    from src.pipelines.outpainting_proout.pipeline import ProOutWorkbenchPipeline
    python = tmp_path / 'python'
    python.touch()
    checkpoint = tmp_path / 'checkpoint'
    checkpoint.mkdir()
    (checkpoint / 'config.yaml').write_text('ModelArguments: {}\n')
    config = {'external_python': str(python), 'research_path': str(tmp_path),
              'checkpoint': str(checkpoint), 'base_model': str(tmp_path)}
    status = ProOutWorkbenchPipeline.inspect_config(config)
    assert not status['available']
    assert any('model.pth' in issue for issue in status['issues'])


def test_iconart_1k_long_edge_is_preserved():
    from src.data.schemas import SampleModel
    sample = SampleModel(id='long', task_type='Outpainting', input_images=['input.png'],
                         width=7561, height=1024)
    assert sample.width == 7561
    with pytest.raises(ValueError):
        SampleModel(id='ordinary', task_type='T2I', width=7561, height=1024)
    with pytest.raises(ValueError):
        SampleModel(id='too_large', task_type='Outpainting', input_images=['input.png'], width=8193)
