from __future__ import annotations

import os
import re
import httpx
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get('WORKBENCH_BROWSER_URL'), reason='requires running workbench and Playwright')


def test_benchmark_image_zoom_navigation_keeps_selection():
    playwright = pytest.importorskip('playwright.sync_api')
    url = os.environ['WORKBENCH_BROWSER_URL']
    bootstrap = httpx.get(url + '/api/bootstrap', timeout=60).json()
    bootstrap.update(pipelines=[next(p for p in bootstrap['pipelines'] if p['name']=='demo')],gpus=[],jobs=[],
                     benchmarks=[{'name':'canvas_multi_object_v1','sample_count':5}])
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=runtime.chromium.executable_path,headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1366,'height':900})
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.route('**/api/bootstrap',lambda route:route.fulfill(json=bootstrap))
        page.goto(url,wait_until='networkidle')
        workspace=page.locator('pipeline-workspace').first
        workspace.locator('[data-mode="benchmark"]').click()
        workspace.locator('[data-benchmark-filter="0"]').click()
        picker=page.locator('benchmark-samples-page')
        playwright.expect(picker.locator('.sample-item')).to_have_count(5)
        playwright.expect(picker.locator('.sample-copy .display-prompt-text').filter(
            has_text=re.compile('^遵从第二幅图的画布指令进行编辑$')
        )).to_have_count(5)
        picker.locator('#sampleSearch').fill('猫狗')
        playwright.expect(picker.locator('.sample-item')).to_have_count(1)
        picker.locator('#sampleSearch').fill('')
        playwright.expect(picker.locator('.sample-item')).to_have_count(5)
        # Inspect an unchecked row; thumbnail clicks must not check the row.
        picker.locator('[data-sample-id="01-cat-dog-swap"]').uncheck()
        playwright.expect(picker.locator('#sampleCount')).to_have_text('已选 4 / 5')
        picker.locator('[data-sample-preview="01-cat-dog-swap"][data-image-index="0"]').click()
        viewer=page.locator('benchmark-samples-page #benchmarkImageDialog')
        playwright.expect(viewer).to_be_visible()
        playwright.expect(viewer.locator('#benchmarkImagePrompt')).to_have_text('遵从第二幅图的画布指令进行编辑')
        image=viewer.locator('#benchmarkPreviewImage')
        playwright.expect(image).to_be_visible()
        playwright.expect(viewer.locator('#benchmarkImageDetails')).to_contain_text('1536 × 1024')
        assert image.get_attribute('src').endswith('/source.png')
        b=image.bounding_box();stage=viewer.locator('#benchmarkImageStage').bounding_box()
        assert b['x']>=stage['x'] and b['y']>=stage['y']
        assert b['x']+b['width']<=stage['x']+stage['width']
        assert b['y']+b['height']<=stage['y']+stage['height']
        viewer.locator('#benchmarkImageZoom').select_option('2')
        assert image.bounding_box()['width'] > b['width'] * 1.9
        viewer.locator('#benchmarkImageZoom').select_option('actual')
        assert image.bounding_box()['width']==1536
        viewer.locator('#benchmarkImageZoom').select_option('1')
        viewer.locator('#benchmarkNextImage').click()
        playwright.expect(image).to_have_attribute('src',re.compile('/annotated.png$'))
        playwright.expect(viewer.locator('#benchmarkImageDetails')).to_contain_text('2 / 2')
        playwright.expect(viewer.locator('#benchmarkNextImage')).to_be_disabled()
        playwright.expect(image).to_be_visible()
        playwright.expect(viewer.locator('#benchmarkImageDetails')).to_contain_text('1536 × 1024')
        page.screenshot(path='logs/benchmark-preview-20261103/canvas-instruction-preview.png',full_page=False)
        viewer.locator('#benchmarkImageTabs').get_by_role('button',name='干净原图',exact=True).click()
        playwright.expect(image).to_have_attribute('src',re.compile('/source.png$'))
        page.keyboard.press('ArrowRight')
        playwright.expect(image).to_have_attribute('src',re.compile('/annotated.png$'))
        page.keyboard.press('Escape')
        playwright.expect(viewer).not_to_be_visible()
        playwright.expect(picker).to_be_visible()
        playwright.expect(picker.locator('[data-sample-id="01-cat-dog-swap"]')).not_to_be_checked()
        playwright.expect(picker.locator('#sampleCount')).to_have_text('已选 4 / 5')
        assert len(page.context.pages)==1
        # Opening the annotated image directly uses the matching full-size input.
        picker.locator('[data-sample-preview="02-three-cup-cycle"][data-image-index="1"]').click()
        playwright.expect(viewer).to_be_visible()
        playwright.expect(image).to_be_visible()
        assert '/02-three-cup-cycle/annotated.png' in image.get_attribute('src')
        page.set_viewport_size({'width':390,'height':844})
        page.wait_for_timeout(150)
        b=image.bounding_box();stage=viewer.locator('#benchmarkImageStage').bounding_box()
        assert b['x']>=stage['x'] and b['y']>=stage['y']
        assert b['x']+b['width']<=stage['x']+stage['width']
        assert b['y']+b['height']<=stage['y']+stage['height']
        assert viewer.evaluate('e=>e.scrollWidth<=e.clientWidth')
        page.screenshot(path='logs/benchmark-preview-20261103/mobile-preview.png',full_page=False)
        viewer.locator('#closeBenchmarkImageBtn').click()
        picker.locator('#applyBenchmarkSamplesBtn').click()
        playwright.expect(workspace.locator('#sampleTotal')).to_have_text('4')
        assert not errors,errors
        browser.close()


def test_multi_reference_preview_can_reach_images_beyond_thumbnails():
    playwright=pytest.importorskip('playwright.sync_api')
    url=os.environ['WORKBENCH_BROWSER_URL']
    bootstrap=httpx.get(url+'/api/bootstrap',timeout=60).json()
    bootstrap.update(pipelines=[next(p for p in bootstrap['pipelines'] if p['name']=='demo')],gpus=[],jobs=[],benchmarks=[{'name':'gallery','sample_count':1}])
    ids=['01-cat-dog-swap','02-three-cup-cycle','03-robot-table-duck','04-articulated-arm-cube']
    urls=[f'/files/benchmarks/canvas_multi_object_v1/{case}/source.png' for case in ids]
    sample={'id':'four-references','task_type':'MultiReference','prompt':'Four reference images','input_image_urls':urls,
            'input_thumbnail_urls':[path.replace('source.png','source-preview.webp') for path in urls]}
    with playwright.sync_playwright() as runtime:
        browser=runtime.chromium.launch(executable_path=runtime.chromium.executable_path,headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1200,'height':800})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/api/bootstrap',lambda route:route.fulfill(json=bootstrap))
        page.route('**/api/benchmarks/gallery/samples?*',lambda route:route.fulfill(json={'samples':[sample]}))
        page.goto(url,wait_until='networkidle')
        row=page.locator('pipeline-workspace').first
        row.locator('[data-mode="benchmark"]').click();row.locator('[data-benchmark-filter="0"]').click()
        playwright.expect(page.locator('benchmark-samples-page [data-sample-preview]')).to_have_count(3)
        page.locator('benchmark-samples-page [data-image-index="1"]').click()
        viewer=page.locator('benchmark-samples-page #benchmarkImageDialog')
        playwright.expect(viewer).to_be_visible()
        playwright.expect(viewer.locator('#benchmarkImageTabs button')).to_have_count(4)
        viewer.locator('#benchmarkImageTabs').get_by_role('button',name='参考图 4',exact=True).click()
        image=viewer.locator('#benchmarkPreviewImage')
        playwright.expect(image).to_have_attribute('src',urls[3]);playwright.expect(image).to_be_visible()
        playwright.expect(viewer.locator('#benchmarkImageDetails')).to_contain_text('4 / 4')
        viewer.locator('#closeBenchmarkImageBtn').click()
        playwright.expect(page.locator('benchmark-samples-page [data-sample-id="four-references"]')).to_be_checked()
        assert not errors
        browser.close()

def test_benchmark_preview_uses_thumbnail_while_original_loads():
    playwright = pytest.importorskip("playwright.sync_api")
    url = os.environ["WORKBENCH_BROWSER_URL"]
    benchmark = "gallery"
    sample_id = "relighting-example"
    bootstrap = httpx.get(url + "/api/bootstrap", timeout=60).json()
    bootstrap.update(
        pipelines=[next(p for p in bootstrap["pipelines"] if p["name"] == "demo")],
        gpus=[], jobs=[], benchmarks=[{"name": benchmark, "sample_count": 1}],
    )
    base = "/files/benchmarks/canvas_multi_object_v1/01-cat-dog-swap"
    source = {"url": f"{base}/source.png", "thumbnail_url": f"{base}/source-preview.webp", "label": "I_src"}
    target = {"url": f"{base}/annotated.png", "thumbnail_url": f"{base}/annotated-preview.webp", "label": "I_gt"}
    sample = {"id": sample_id, "task_type": "T2I", "prompt": "Relight the subject", "preview_images": [source, target]}
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        original_requests = []
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        page.route(f"**/api/benchmarks/{benchmark}/samples?*",
                   lambda route: route.fulfill(json={"samples": [sample]}))
        page.route("**" + target["url"], lambda route: original_requests.append(route))
        page.route("**" + source["url"], lambda route: route.abort())
        page.goto(url, wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        workspace.locator('[data-mode="benchmark"]').click()
        workspace.locator('[data-benchmark-filter="0"]').click()
        picker = page.locator("benchmark-samples-page")
        button = picker.locator(f'[data-sample-preview="{sample_id}"][data-image-index="1"]')
        playwright.expect(button.locator("img")).to_have_js_property("complete", True)
        assert not original_requests
        button.click()

        viewer = picker.locator("#benchmarkImageDialog")
        placeholder = viewer.locator(".benchmark-image-placeholder")
        original = viewer.locator("#benchmarkPreviewImage")
        zoom = viewer.locator("#benchmarkImageZoom")
        playwright.expect(placeholder).to_be_visible()
        playwright.expect(placeholder).to_have_attribute("src", target["thumbnail_url"])
        playwright.expect(original).to_be_hidden()
        playwright.expect(zoom).to_be_disabled()
        assert len(original_requests) == 1

        original_requests[0].continue_()
        playwright.expect(original).to_be_visible()
        playwright.expect(original).to_have_attribute("src", target["url"])
        playwright.expect(placeholder).to_be_hidden()
        playwright.expect(zoom).to_be_enabled()
        playwright.expect(viewer.locator("#benchmarkImageDetails")).to_contain_text("×")

        viewer.locator("#benchmarkPrevImage").click()
        playwright.expect(viewer.locator("#benchmarkImageError")).to_contain_text("原图载入失败")
        playwright.expect(placeholder).to_be_visible()
        playwright.expect(placeholder).to_have_attribute("src", source["thumbnail_url"])
        playwright.expect(original).to_be_hidden()
        viewer.locator("#closeBenchmarkImageBtn").click()
        playwright.expect(viewer).to_be_hidden()
        browser.close()
