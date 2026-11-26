"""Opt-in real browser check; submission is intercepted so no GPU job is launched."""
import io
import os
from pathlib import Path

import httpx
from PIL import Image
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get('WORKBENCH_BROWSER_URL'), reason='requires workbench and Chromium')


def test_relighting_inputs_direction_and_official_reference_viewer():
    playwright = pytest.importorskip('playwright.sync_api')
    url = os.environ['WORKBENCH_BROWSER_URL']
    bootstrap = httpx.get(url + '/api/bootstrap', timeout=60, trust_env=False).json()
    bootstrap['pipelines'] = [p for p in bootstrap['pipelines'] if p['name'] in ['ic_light_fc', 'ic_light_fbc']]
    bootstrap['benchmarks'] = [b for b in bootstrap['benchmarks'] if b['name'] == 'ic_light_official_fbc']
    bootstrap['jobs'] = []
    bootstrap['gpus'] = [{'id': '1', 'name': 'test GPU', 'memory_free_mb': 8000}]
    fixtures = []
    for name, size, color in [('foreground.png', (320, 480), 'red'), ('background.png', (640, 320), 'blue')]:
        buffer = io.BytesIO()
        Image.new('RGB', size, color).save(buffer, format='PNG')
        fixtures.append({'name': name, 'mimeType': 'image/png', 'buffer': buffer.getvalue()})
    output = Path('output/relighting-integration')
    output.mkdir(parents=True, exist_ok=True)
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1550, 'height': 1050})
        errors, posted, uploaded = [], [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/api/bootstrap', lambda route: route.fulfill(json=bootstrap))
        def upload(route):
            path = f'.uploads/mock/{len(uploaded)}.png'
            uploaded.append(path)
            route.fulfill(json={'path': path, 'url': '/mock.png'})
        page.route('**/api/uploads', upload)
        def submit(route):
            posted.append(route.request.post_data_json)
            route.fulfill(status=201, json={'id': 'mock-relight', 'status': 'completed', 'total': 1,
                          'completed': 1, 'progress': 1, 'results': [], 'errors': [], 'active': {}})
        page.route('**/api/jobs', submit)
        page.goto(url, wait_until='networkidle')
        workspace = page.locator('pipeline-workspace').first
        workspace.locator('[data-action="pipeline"]').select_option('ic_light_fbc')
        workspace.locator('#taskType').select_option('BackgroundRelighting')
        playwright.expect(workspace.locator('#uploadLabel')).to_contain_text('第 1 张：前景')
        workspace.locator('#imageInput').set_input_files(fixtures)
        playwright.expect(workspace.locator('#referenceCount')).to_contain_text('2/2')
        playwright.expect(workspace.locator('#widthInput')).to_have_value('448')
        playwright.expect(workspace.locator('#heightInput')).to_have_value('640')
        workspace.locator('#promptInput').fill('portrait, cinematic lighting')
        page.screenshot(path=str(output / 'platform-background-relighting.png'))
        workspace.locator('#runBtn').click()
        page.wait_for_timeout(300)
        assert posted[0]['custom_samples'][0]['task_type'] == 'BackgroundRelighting'
        assert posted[0]['custom_samples'][0]['input_images'] == uploaded
        assert len(uploaded) == 2
        # No generation is sent for this second workspace; check the direction UI and one-image limit.
        workspace.locator('[data-action="pipeline"]').select_option('ic_light_fc')
        workspace.locator('#taskType').select_option('Relighting')
        playwright.expect(workspace.locator('#relightOptions')).to_be_visible()
        workspace.locator('#relightSource').select_option('Top Light')
        playwright.expect(workspace.locator('#relightSource')).to_have_value('Top Light')
        workspace.locator('[data-mode="benchmark"]').click()
        workspace.locator('[data-benchmark-filter="0"]').click()
        picker = page.locator('benchmark-samples-page')
        picker.locator('#sampleTaskFilter').select_option('BackgroundRelighting')
        playwright.expect(picker.locator('#sampleFilterCount')).to_have_text('5 个样本')
        picker.locator('[data-sample-preview="ic_light_official_fbc::fbc-01"][data-image-index="2"]').click()
        viewer = picker.locator('#benchmarkImageDialog')
        playwright.expect(viewer.locator('#benchmarkImageTitle')).to_contain_text('非实拍 GT')
        playwright.expect(viewer.locator('#benchmarkPreviewImage')).to_be_visible()
        page.screenshot(path=str(output / 'platform-official-reference.png'))
        assert not errors, errors
        browser.close()
