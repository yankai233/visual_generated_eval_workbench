"""Check input/reference isolation, real-photo attribution and saved asset digests."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from PIL import Image
import requests
from src.data.benchmark_loader import load_benchmark
from src.utils.paths import BENCHMARK_ROOT

EXPECTED = {'ic_light_official_fc': 16, 'ic_light_official_fbc': 5,
            'ic_light_real_mit': 36, 'ic_light_real_wildrelight': 18,
            'ic_light_real_backgrounds': 12, 'ic_light_real_portraits_fbc': 12}


def main():
    session = requests.Session()
    session.trust_env = False
    summary = []
    for name, expected in EXPECTED.items():
        samples = load_benchmark(BENCHMARK_ROOT, name, language='en')
        assert len(samples) == expected, (name, len(samples))
        directory = BENCHMARK_ROOT / name
        for sample in samples:
            assert sample.extra['has_ground_truth'] is False
            if name.startswith('ic_light_real_'):
                assert sample.extra['source']['capture_type'] == 'real_photograph'
            expected_images = 2 if sample.task_type == 'BackgroundRelighting' else 1
            assert len(sample.input_images) == expected_images
            assert sample.width % 64 == 0 and sample.height % 64 == 0
            for preview in sample.extra.get('preview_images', []):
                if 'GT' in preview['label']:
                    assert str((directory / preview['path']).resolve()) not in sample.input_images
        inventory = json.loads((directory / 'provenance/assets.json').read_text())
        for asset in inventory:
            path = directory / asset['path']
            assert hashlib.sha256(path.read_bytes()).hexdigest() == asset['sha256'], path
            with Image.open(path) as image:
                image.load()
                assert min(image.size) >= 64, (path, image.size)
        response = session.get(f'http://127.0.0.1:7861/api/benchmarks/{name}/samples?language=en', timeout=30)
        response.raise_for_status()
        public = response.json()['samples']
        assert len(public) == expected
        for url in public[0]['input_image_urls']:
            r = session.get('http://127.0.0.1:7861' + url, timeout=15)
            r.raise_for_status()
        summary.append({'benchmark': name, 'samples': len(samples), 'assets_verified': len(inventory),
                        'task_type': samples[0].task_type, 'has_ground_truth': False, 'api_status': response.status_code})
    bootstrap = session.get('http://127.0.0.1:7861/api/bootstrap', timeout=30).json()
    pipelines = [p for p in bootstrap['pipelines'] if p['name'] in ['ic_light_fc', 'ic_light_fbc']]
    assert len(pipelines) == 2
    assert all(p['config_statuses']['default']['available'] for p in pipelines)
    report = {'status': 'passed', 'total_samples': sum(x['samples'] for x in summary),
              'benchmarks': summary, 'pipelines': [p['name'] for p in pipelines],
              'scope': 'Asset/API audit, not a full benchmark metric evaluation'}
    out = ROOT / 'output/relighting-integration/asset-audit.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
