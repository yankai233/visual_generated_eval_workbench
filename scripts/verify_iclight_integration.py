"""Run real IC-Light benchmark samples through the deployed workbench API."""
import argparse
import json
from pathlib import Path
import time

from PIL import Image
import requests

BASE = 'http://127.0.0.1:7861'
OUT = Path(__file__).resolve().parents[1] / 'output/relighting-integration'
SESSION = requests.Session()
SESSION.trust_env = False


def samples(name):
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        response = SESSION.get(f'{BASE}/api/benchmarks/{name}/samples', timeout=30)
        if response.ok:
            return response.json()['samples']
        time.sleep(5)
    raise TimeoutError(f'Benchmark did not become available: {name}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--benchmarks', nargs='*')
    parser.add_argument('--report-name', default='gpu-verification.json')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    reports = []
    plans = [('ic_light_official_fc', 'ic_light_fc'), ('ic_light_official_fbc', 'ic_light_fbc'),
             ('ic_light_real_mit', 'ic_light_fc'), ('ic_light_real_wildrelight', 'ic_light_fc'),
             ('ic_light_real_backgrounds', 'ic_light_fbc'),
             ('ic_light_real_portraits_fbc', 'ic_light_fbc')]
    if args.benchmarks:
        plans = [p for p in plans if p[0] in args.benchmarks]
    for benchmark, pipeline in plans:
        sample = samples(benchmark)[0]
        response = SESSION.post(BASE + '/api/jobs', json={
            'input_mode': 'benchmark', 'save_images': True,
            'benchmarks': [{'name': benchmark, 'language': 'en', 'sample_ids': [sample['id']]}],
            'pipelines': [{'pipeline': pipeline, 'config_name': 'default', 'gpu_ids': ['0']}],
        }, timeout=30)
        response.raise_for_status()
        job_id = response.json()['id']
        print('SUBMITTED', benchmark, job_id, flush=True)
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            response = SESSION.get(f'{BASE}/api/jobs/{job_id}', timeout=20)
            response.raise_for_status()
            job = response.json()
            if job['status'] in ['completed', 'completed_with_errors', 'failed', 'cancelled', 'interrupted']:
                break
            time.sleep(2)
        else:
            SESSION.post(f'{BASE}/api/jobs/{job_id}/cancel', timeout=20)
            raise TimeoutError(f'Inference timed out; cancelled job {job_id}')
        if job['status'] != 'completed' or job.get('failed', 0):
            raise RuntimeError(json.dumps(job, ensure_ascii=False))
        result = job['results'][0]
        paths = result.get('images', [])
        if not paths:
            raise ValueError(f'No output paths: {result}')
        for path in paths:
            with Image.open(path) as image:
                image.load()
                assert image.size == (sample['width'], sample['height']), image.size
        reports.append({'benchmark': benchmark, 'pipeline': pipeline, 'job_id': job_id,
                        'status': job['status'], 'result': result})
        (OUT / args.report_name).write_text(json.dumps(reports, ensure_ascii=False, indent=2) + '\n')
        print('PASSED', benchmark, paths, flush=True)
    print('ALL GPU CHECKS PASSED', flush=True)


if __name__ == '__main__':
    main()
