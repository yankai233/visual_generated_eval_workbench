"""Read-only live dataset regression; no generation jobs or dataset writes."""
import os
from urllib.parse import urlsplit

import pytest


pytestmark = pytest.mark.skipif(not os.environ.get('WORKBENCH_BROWSER_URL'),
                                reason='requires workbench, Prism demo worker, and Playwright')


def wait_images(page):
    page.wait_for_function("""() => [...document.querySelectorAll('.image-pair img')]
        .every(im => im.complete && im.naturalWidth > 0)""")


def test_dataset_inputs_layers_and_navigation():
    from playwright.sync_api import sync_playwright, expect

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1600, 'height': 1100})
        page.set_default_timeout(60000)
        errors = []
        dataset_requests = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: dataset_requests.append(request.url)
                if urlsplit(request.url).path.startswith('/api/datasets/') else None)
        base = os.environ['WORKBENCH_BROWSER_URL'].rstrip('/')
        page.goto(base)
        page.get_by_role('link', name='查看数据集', exact=True).click()
        expect(page).to_have_url(base + '/datasets')
        expect(page.locator('#recordCount')).to_have_text('87 条')
        wait_images(page)
        expect(page.locator('#externalText')).to_contain_text('无外部文本')
        gt = page.locator('.image-pair img').nth(1).get_attribute('src')
        page.locator('#inputMode').select_option('scribble_text')
        expect(page.locator('#externalText')).to_contain_text('Move the')
        wait_images(page)
        assert page.locator('.image-pair img').nth(1).get_attribute('src').replace('scribble_text', 'canvas_only') == gt
        page.locator('#inputMode').select_option('canvas_text')
        expect(page.locator('#externalText')).to_contain_text('Move the')
        wait_images(page)
        page.screenshot(path='/tmp/prism-demo-quality.png', full_page=True)
        page.locator('#statusFilter').select_option('blocked_by_audit')
        expect(page.locator('#recordCount')).to_have_text('17 条')
        expect(page.locator('#recordDetail')).to_contain_text('没有有效训练输入或 GT')
        expect(page.locator('.image-pair')).to_have_count(0)
        page.locator('#recordSearch').fill('no-such-sample')
        expect(page.locator('#recordCount')).to_have_text('0 条')
        page.locator('#recordSearch').clear()

        page.get_by_role('button', name='PrismLayersPro · 图层演示', exact=True).click()
        expect(page.locator('#layerCanvas')).to_have_attribute('data-scene', 'PrismLayersPro/000016451', timeout=60000)
        expect(page.locator('#layerList .layer-row').first).to_be_visible()
        count = page.locator('#layerList .layer-row').count()
        assert count > 1
        # Select a non-top layer, then keyboard move: it must become foreground.
        row = page.locator('#layerList .layer-row').last
        layer = row.get_attribute('data-layer-id')
        row.click()
        old_x = float(page.locator('#layerX').input_value())
        page.locator('#layerCanvas').focus()
        page.keyboard.press('ArrowRight')
        expect(page.locator('#layerX')).to_have_value(str(int(old_x + 1)))
        assert page.locator('#layerCanvas > g').last.get_attribute('data-layer') == layer
        page.locator('#layerScale').fill('75')
        page.locator('#layerScale').press('Tab')
        expect(page.locator(f'#layerCanvas [data-layer="{layer}"]')).to_have_attribute('transform',
            __import__('re').compile(r'scale\(0.75\)'))
        page.locator(f'[data-visible="{layer}"]').uncheck()
        expect(page.locator(f'#layerCanvas [data-layer="{layer}"]')).to_have_attribute('opacity','0')
        page.locator(f'[data-visible="{layer}"]').check()
        page.locator('#layerBack').click()
        assert page.locator('#layerCanvas > g').first.get_attribute('data-layer') == layer
        page.locator('#undoLayer').click()
        assert page.locator('#layerCanvas > g').last.get_attribute('data-layer') == layer
        # Pointer drag changes the SVG transform and coordinates.
        target = page.locator(f'#layerCanvas [data-layer="{layer}"] image')
        box = target.bounding_box()
        if box and box['width'] > 15 and box['height'] > 15:
            before = page.locator(f'#layerCanvas [data-layer="{layer}"]').get_attribute('transform')
            x, y = box['x'] + box['width']/2, box['y'] + box['height']/2
            page.mouse.move(x,y); page.mouse.down(); page.mouse.move(x+20,y+15,steps=5); page.mouse.up()
            assert page.locator(f'#layerCanvas [data-layer="{layer}"]').get_attribute('transform') != before
        page.screenshot(path='/tmp/prism-demo-layers.png', full_page=True)
        # Multi-selection uses one translation and preserves internal layer order.
        page.locator('#layerList .layer-row').nth(1).click(modifiers=['Shift'])
        expect(page.locator('#selectedLabel')).to_contain_text('已选 2 层')
        selected_ids = page.locator('#layerList .layer-row.active').evaluate_all('(rows)=>rows.map(r=>r.dataset.layerId)')
        before_order = page.locator('#layerCanvas > g').evaluate_all('(rows)=>rows.map(r=>r.dataset.layer)')
        before = {sid: page.locator(f'#layerCanvas [data-layer="{sid}"]').get_attribute('transform') for sid in selected_ids}
        page.locator('#layerCanvas').focus(); page.keyboard.press('Shift+ArrowRight')
        after_order = page.locator('#layerCanvas > g').evaluate_all('(rows)=>rows.map(r=>r.dataset.layer)')
        assert after_order[-2:] == [sid for sid in before_order if sid in selected_ids]
        import re
        for sid in selected_ids:
            old_x = float(re.match(r'translate\(([^ ]+)',before[sid]).group(1))
            after = page.locator(f'#layerCanvas [data-layer="{sid}"]').get_attribute('transform')
            assert float(re.match(r'translate\(([^ ]+)',after).group(1)) == pytest.approx(old_x+10)
        with page.expect_download() as download:
            page.locator('#exportPng').click()
        assert download.value.suggested_filename.endswith('-manual-preview.png')
        # Whole collection lookup and switching to a reviewed pilot scene.
        page.locator('#proSearch').fill('000006462')
        page.locator('#proSearchForm button').click()
        expect(page.locator('#proTotal')).to_contain_text('找到 1 个')
        page.locator('#loadPro').click()
        expect(page.locator('#layerCanvas')).to_have_attribute('data-scene','PrismLayersPro/000006462', timeout=60000)
        expect(page.locator('#layerAudit')).not_to_contain_text('不在本轮审核范围')
        page.locator('#layerScale').fill('50'); page.locator('#layerScale').press('Tab')
        page.locator('#resetLayers').click()
        expect(page.locator('#layerScale')).to_have_value('100')
        page.set_viewport_size({'width':390,'height':844})
        page.get_by_role('button',name='输入与 GT',exact=True).click()
        page.locator('#statusFilter').select_option('accepted')
        expect(page.locator('#recordCount')).to_have_text('87 条')
        wait_images(page)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 1')
        page.screenshot(path='/tmp/prism-demo-mobile.png', full_page=True)
        assert dataset_requests and all(url.startswith(base + '/api/datasets/') for url in dataset_requests)
        assert not errors, errors
        browser.close()


def test_dataset_catalog_failure_stays_on_workbench_port():
    from playwright.sync_api import sync_playwright, expect

    base = os.environ['WORKBENCH_BROWSER_URL'].rstrip('/')
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=['--no-sandbox'])
        page = browser.new_page()
        requests = []

        def fail_catalog(route):
            requests.append(route.request.url)
            route.fulfill(status=503, json={'detail': 'Preview service unavailable'})

        page.route('**/api/datasets/catalog?*', fail_catalog)
        page.goto(base + '/datasets')
        expect(page.locator('#service')).to_have_text('数据加载失败')
        assert requests == [base + '/api/datasets/catalog?collection=v2']
        browser.close()


def test_every_record_has_honest_timings():
    from playwright.sync_api import sync_playwright, expect

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=['--no-sandbox'])
        page = browser.new_page(viewport={'width':1600,'height':1100})
        page.goto(os.environ['WORKBENCH_BROWSER_URL'] + '/datasets')
        expect(page.locator('#recordCount')).to_have_text('87 条',timeout=60000)
        page.get_by_role('button',name='逐样本耗时',exact=True).click()
        expect(page.locator('#timingRows tr')).to_have_count(126,timeout=60000)
        expect(page.locator('#timingSummary')).to_contain_text('历史每条编辑的端到端构造耗时未记录')
        page.locator('#timingOperation').select_option('attribute')
        expect(page.locator('#timingRows')).to_contain_text('v1 复用')
        page.locator('#timingSort').select_option('slow')
        with page.expect_download() as download:
            page.locator('#downloadTiming').click()
        assert download.value.suggested_filename == 'prism-v2-timings.json'
        page.screenshot(path='/tmp/prism-demo-timing.png',full_page=True)
        page.locator('#timingRows button').first.click()
        expect(page.locator('#qualityPanel')).to_be_visible()
        browser.close()


def test_canvas_note_is_beside_the_selected_circle():
    import hashlib
    import io
    import httpx
    from PIL import Image
    from playwright.sync_api import sync_playwright, expect

    api=os.environ.get('PRISM_DEMO_TEST_URL', os.environ['WORKBENCH_BROWSER_URL']).rstrip('/')+'/api/datasets/'
    uid='PrismLayersReal/case_345/add_00_00'
    records=httpx.get(api+'catalog',timeout=30).json()['records']
    record=next(r for r in records if r['uid']==uid)
    assert record['annotation_layout']=='near_circle_v1'
    layout=record['instruction']['canvas_note_layout']
    assert layout['side']=='above'
    assert abs(layout['circle_bbox'][1]-layout['bbox'][3]-layout['gap'])<=1
    assert layout['bbox'][1]>200  # The old image-wide header was at y=8.
    response=httpx.get(api+'preview',params={'uid':uid,'kind':'annotated'},timeout=60)
    response.raise_for_status()
    with Image.open(io.BytesIO(response.content)) as im:
        digest=hashlib.sha256(f'{im.mode}:{im.size}'.encode());digest.update(im.tobytes())
        assert digest.hexdigest()==record['expected_hashes']['annotated']
    with sync_playwright() as runtime:
        browser=runtime.chromium.launch(headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1600,'height':1100})
        page.goto(os.environ['WORKBENCH_BROWSER_URL']+'/datasets')
        expect(page.locator('#recordCount')).to_have_text('87 条',timeout=60000)
        page.locator('#operationFilter').select_option('add')
        page.locator('#recordSearch').fill('case_345')
        expect(page.locator('#recordCount')).to_have_text('1 条')
        wait_images(page)
        expect(page.locator('#externalText')).to_contain_text('无外部文本')
        page.locator('.image-pair').screenshot(path='/tmp/prism-near-circle-ui.png')
        page.locator('#inputMode').select_option('scribble_text')
        expect(page.locator('#externalText')).to_contain_text('Add the teddy bear')
        wait_images(page)
        assert record['annotation_validation']['status']=='passed'
        browser.close()
