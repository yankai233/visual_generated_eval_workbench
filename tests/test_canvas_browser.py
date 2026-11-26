"""WORKBENCH_BROWSER_URL=http://127.0.0.1:17861 pytest tests/test_canvas_browser.py"""
from __future__ import annotations

import os
import re
from pathlib import Path

import httpx
import pytest

from src.utils.paths import BENCHMARK_ROOT

pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires a running workbench")


def test_canvas_drawing_custom_submission_cloning_and_benchmark_loading():
    playwright = pytest.importorskip("playwright.sync_api")
    url = os.environ["WORKBENCH_BROWSER_URL"]
    bootstrap = httpx.get(url + "/api/bootstrap", timeout=60).json()
    demo = next(p for p in bootstrap["pipelines"] if p["name"] == "demo")
    assert "CanvasEdit" in demo["supported_tasks"]
    bootstrap.update(pipelines=[demo], gpus=[], jobs=[])
    submissions = []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=runtime.chromium.executable_path, headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1600, "height": 1100})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        def capture(route):
            submissions.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": "canvas-browser", "status": "completed", "progress": 1, "total": 1, "completed": 1, "results": [], "active": {}, "errors": []})
        page.route("**/api/jobs", capture)
        page.goto(url, wait_until="networkidle")
        first = page.locator("pipeline-workspace").first
        first.locator("#taskType").select_option("CanvasEdit")
        source = BENCHMARK_ROOT / "canvas_multi_object_v1/01-cat-dog-swap/source.png"
        first.locator("#imageInput").set_input_files(str(source))
        assert first.locator("#canvasEntry, #openCanvasBtn, #canvasText").count() == 0
        first.locator("[data-reference-index='0']").click()
        playwright.expect(first.locator("#canvasDialog")).to_be_visible()
        drawing = first.locator("#drawingCanvas")

        def move(x, y):
            box = drawing.bounding_box()
            page.mouse.move(box["x"] + x * box["width"], box["y"] + y * box["height"])
        def draw(tool, points):
            first.locator(f'[data-canvas-tool="{tool}"]').click()
            move(*points[0]); page.mouse.down()
            for point in points[1:]:
                move(*point)
            page.mouse.up()

        draw("ellipse", [(.08, .12), (.3, .4)])
        draw("rect", [(.65, .15), (.85, .4)])
        draw("arrow", [(.32, .22), (.62, .22)])
        draw("polygon", [(.4, .32), (.5, .32), (.53, .4), (.4, .42)])
        draw("pen", [(.1, .46), (.13, .48), (.17, .45)])
        first.locator('[data-canvas-tool="text"]').click()
        move(.35, .1)
        page.mouse.down(); page.mouse.up()
        playwright.expect(first.locator("#canvasInlineText")).to_be_focused()
        first.locator("#canvasInlineText").fill("猫和狗交换位置 / swap")
        first.locator("#canvasInlineText").click(button="right")
        playwright.expect(first.locator("#canvasSelectionCount")).to_have_text("6 个标注 · 已选 0")
        first.locator("#canvasSelectAll").click()
        playwright.expect(first.locator("#canvasSelectionCount")).to_have_text("6 个标注 · 已选 6")
        move(.14, .2); page.mouse.down(); move(.16, .22); page.mouse.up()
        first.locator("#canvasDelete").click()
        playwright.expect(first.locator("#canvasSelectionCount")).to_have_text("0 个标注 · 已选 0")
        first.locator("#canvasUndo").click()
        playwright.expect(first.locator("#canvasSelectionCount")).to_have_text("6 个标注 · 已选 0")
        first.locator("#canvasRedo").click()
        playwright.expect(first.locator("#canvasSelectionCount")).to_have_text("0 个标注 · 已选 0")
        first.locator("#canvasUndo").click()
        page.screenshot(path="logs/canvas-20261103/drawing-desktop.png", full_page=True)
        first.locator("#canvasApply").click()
        playwright.expect(first.locator("#canvasDialog")).not_to_be_visible()
        playwright.expect(first.locator("#canvasStatus")).to_contain_text("6 个标注")
        assert first.locator("#referencePreview img").get_attribute("src").startswith("data:image/png")
        first.locator("#promptInput").fill("")
        playwright.expect(first.locator("#runBtn")).to_be_enabled()
        first.locator("#saveImagesInput").uncheck()
        first.locator("#runBtn").click()
        playwright.expect(first.locator("#runBtn")).to_be_enabled(timeout=20000)
        assert len(submissions) == 1
        sample = submissions[0]["custom_samples"][0]
        assert sample["task_type"] == "CanvasEdit" and sample["prompt"] == ""
        assert len(sample["input_images"]) == 2
        assert len(sample["extra"]["canvas"]["annotations"]) == 6
        assert "猫和狗" in sample["extra"]["canvas"]["annotations"][-1]["text"]
        # A clone carries both the original File and the vector instructions.
        before = page.locator("pipeline-workspace").count()
        page.locator("#addModelBtn").click()
        playwright.expect(page.locator("pipeline-workspace")).to_have_count(before + 1)
        clone = page.locator("pipeline-workspace").last
        playwright.expect(clone.locator("#canvasStatus")).to_contain_text("6 个标注")
        clone.locator("#clearImagesBtn").click()
        playwright.expect(first.locator("#canvasStatus")).to_contain_text("6 个标注")
        # Saved upload paths restore the source and annotations after a refresh.
        page.reload(wait_until="networkidle")
        first = page.locator("pipeline-workspace").first
        playwright.expect(first.locator("#canvasStatus")).to_contain_text("6 个标注", timeout=20000)
        first.locator("[data-edit-canvas]").click()
        first.locator("#canvasSampleSelect").select_option("03-robot-table-duck")
        first.locator("#loadCanvasSampleBtn").click()
        playwright.expect(first.locator("#canvasStatus")).to_contain_text("8 个标注")
        playwright.expect(first.locator("#promptInput")).to_have_value("遵从第二幅图的画布指令进行编辑")
        playwright.expect(first.locator("#canvasSelectionCount")).to_have_text("8 个标注 · 已选 0")
        first.locator("#canvasCancel").click()
        first.locator('[data-mode="benchmark"]').click()
        first.locator(".benchmark-folder > summary").filter(has_text="画布编辑").click()
        first.locator(".benchmark-folder > summary").filter(has_text="多对象编辑").click()
        row = first.locator(".benchmark-item").filter(has_text="canvas_multi_object_v1")
        row.get_by_role("button", name="筛选样本").click()
        playwright.expect(page.locator("benchmark-samples-page .sample-item")).to_have_count(5)
        playwright.expect(page.locator("benchmark-samples-page #sampleList img")).to_have_count(10)
        page.locator("benchmark-samples-page #sampleTaskFilter").select_option("CanvasEdit")
        playwright.expect(page.locator("benchmark-samples-page .sample-item")).to_have_count(5)
        page.screenshot(path="logs/canvas-20261103/benchmark-picker.png", full_page=True)
        page.locator("benchmark-samples-page").get_by_role("button", name="取消").click()
        first.locator('[data-mode="custom"]').click()
        page.set_viewport_size({"width": 390, "height": 844})
        first.locator("[data-edit-canvas]").click()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert first.locator("#canvasDialog").evaluate("e => e.scrollWidth <= e.clientWidth")
        page.screenshot(path="logs/canvas-20261103/drawing-mobile.png", full_page=True)
        assert not errors
        browser.close()


def test_inline_text_resize_handles_and_image_entry():
    import json
    playwright = pytest.importorskip('playwright.sync_api')
    url = os.environ['WORKBENCH_BROWSER_URL']
    bootstrap = httpx.get(url + '/api/bootstrap', timeout=60).json()
    bootstrap.update(pipelines=[next(p for p in bootstrap['pipelines'] if p['name'] == 'demo')], gpus=[], jobs=[])
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=runtime.chromium.executable_path, headless=True, args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1600, 'height': 1100})
        page.add_init_script('''
            const createObjectURL = URL.createObjectURL.bind(URL);
            URL.createObjectURL = blob => {
                if (blob.type === 'application/json') window.lastCanvasExport = blob;
                return createObjectURL(blob);
            };
            const click = HTMLAnchorElement.prototype.click;
            HTMLAnchorElement.prototype.click = function() {
                if (this.download !== 'canvas-instruction.json') return click.call(this);
            };
        ''')
        errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/api/bootstrap', lambda route: route.fulfill(json=bootstrap))
        page.goto(url, wait_until='networkidle')
        row = page.locator('pipeline-workspace').first
        row.locator('#taskType').select_option('CanvasEdit')
        row.locator('#imageInput').set_input_files(str(BENCHMARK_ROOT / 'canvas_multi_object_v1/01-cat-dog-swap/source.png'))
        row.locator('[data-edit-canvas]').click()
        drawing = row.locator('#drawingCanvas')
        playwright.expect(row.locator('#canvasDialog')).to_be_visible()

        def move(x, y):
            box = drawing.bounding_box()
            page.mouse.move(box['x'] + x * box['width'], box['y'] + y * box['height'])
        def click(x, y):
            move(x, y); page.mouse.down(); page.mouse.up()
        def drag(tool, start, end, shift=False):
            row.locator(f'[data-canvas-tool="{tool}"]').click()
            if shift: page.keyboard.down('Shift')
            move(*start); page.mouse.down(); move(*end); page.mouse.up()
            if shift: page.keyboard.up('Shift')
        def export():
            row.locator('#canvasExport').click()
            return json.loads(page.evaluate('window.lastCanvasExport.text()'))
        def resize(handle, target):
            control = row.locator(f'[data-canvas-handle="{handle}"]')
            control.hover(); page.mouse.down(); move(*target); page.mouse.up()

        drag('rect', (.1, .15), (.3, .35))
        playwright.expect(row.locator('.canvas-handle')).to_have_count(8)
        resize('se', (.4, .45))
        first = export()['annotations'][0]
        assert first['points'][1] == pytest.approx([.4, .45], abs=.003)
        click(.2, .25)  # The completed rectangle can be grabbed without choosing another tool.
        move(.2, .25); page.mouse.down(); move(.25, .3); page.mouse.up()
        moved = export()['annotations'][0]
        assert moved['points'][0] == pytest.approx([.15, .2], abs=.003)
        row.locator('#canvasUndo').click()
        assert export()['annotations'][0]['points'][0] == pytest.approx([.1, .15], abs=.003)

        drag('ellipse', (.52, .12), (.68, .34), shift=True)
        doc = export(); ellipse = doc['annotations'][1]
        dx = abs(ellipse['points'][1][0] - ellipse['points'][0][0]) * (doc['width'] - 1)
        dy = abs(ellipse['points'][1][1] - ellipse['points'][0][1]) * (doc['height'] - 1)
        assert abs(dx - dy) < 2

        row.locator('[data-canvas-tool="text"]').click(); click(.12, .55)
        text = row.locator('#canvasInlineText')
        playwright.expect(text).to_be_focused()
        text.fill('交换位置 / swap\n第二行')
        click(.88, .45)  # Outside click commits the current text without adding an empty label.
        playwright.expect(text).not_to_be_visible()
        assert len(export()['annotations']) == 3
        box = drawing.bounding_box()
        drawing.dblclick(position={'x': box['width'] * .16, 'y': box['height'] * .565})
        playwright.expect(text).to_be_focused()
        playwright.expect(text).to_have_value('交换位置 / swap\n第二行')
        text.fill('重编的文字 / revised'); click(.88, .45)
        assert export()['annotations'][2]['text'] == '重编的文字 / revised'
        click(.85, .55); playwright.expect(text).to_be_focused()
        text.click(button='right')
        assert len(export()['annotations']) == 3  # Empty text boxes never enter the saved protocol.
        box = drawing.bounding_box()
        drawing.dblclick(position={'x': box['width'] * .16, 'y': box['height'] * .565})
        text.fill('这次取消'); text.press('Escape')
        playwright.expect(row.locator('#canvasDialog')).to_be_visible()
        assert export()['annotations'][2]['text'] == '重编的文字 / revised'

        row.locator('[data-canvas-tool="select"]').click(); click(.16, .565)
        playwright.expect(row.locator('.canvas-handle')).to_have_count(4)
        original_font = export()['annotations'][2]['font_size']
        corner = row.locator('[data-canvas-handle="se"]').bounding_box()
        page.mouse.move(corner['x'] + corner['width'] / 2, corner['y'] + corner['height'] / 2)
        page.mouse.down(); page.mouse.move(corner['x'] + corner['width'] / 2 + 60, corner['y'] + corner['height'] / 2 + 15); page.mouse.up()
        assert export()['annotations'][2]['font_size'] > original_font
        row.locator('#canvasUndo').click()
        assert export()['annotations'][2]['font_size'] == original_font

        drag('arrow', (.4, .3), (.76, .43))  # Drawing from a rectangle edge must create an arrow.
        playwright.expect(row.locator('.canvas-handle')).to_have_count(2)
        resize('end', (.84, .50))
        assert export()['annotations'][3]['points'][1] == pytest.approx([.84, .5], abs=.003)
        row.locator('#canvasApply').click()
        saved_preview = row.locator('#referencePreview img').get_attribute('src')
        row.locator('[data-reference-index="0"]').click()
        playwright.expect(row.locator('#canvasSelectionCount')).to_have_text('4 个标注 · 已选 0')
        row.locator('#canvasClear').click(); row.locator('#canvasCancel').click()
        assert row.locator('#referencePreview img').get_attribute('src') == saved_preview
        playwright.expect(row.locator('#canvasStatus')).to_contain_text('4 个标注')
        assert not errors
        browser.close()


@pytest.mark.parametrize('viewport,image_size', [
    ((1920, 1080), (1024, 1536)), ((1366, 768), (1536, 1024)),
    ((1116, 869), (1024, 1024)), ((900, 600), (600, 2000)), ((390, 844), (640, 1280)),
])
def test_canvas_fits_entire_image_and_tracks_viewport(viewport, image_size):
    import io
    from PIL import Image
    playwright = pytest.importorskip('playwright.sync_api')
    url = os.environ['WORKBENCH_BROWSER_URL']
    bootstrap = httpx.get(url + '/api/bootstrap', timeout=60).json()
    bootstrap.update(pipelines=[next(p for p in bootstrap['pipelines'] if p['name'] == 'demo')], gpus=[], jobs=[])
    buffer = io.BytesIO(); Image.new('RGB', image_size, '#789a85').save(buffer, 'PNG')
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=runtime.chromium.executable_path, headless=True, args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': viewport[0], 'height': viewport[1]})
        errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/api/bootstrap', lambda route: route.fulfill(json=bootstrap))
        page.goto(url, wait_until='networkidle')
        row = page.locator('pipeline-workspace').first
        row.locator('#taskType').select_option('CanvasEdit')
        row.locator('#imageInput').set_input_files({'name': 'portrait.png', 'mimeType': 'image/png', 'buffer': buffer.getvalue()})
        row.locator('[data-edit-canvas]').click()
        playwright.expect(row.locator('#canvasDialog')).to_be_visible()
        page.wait_for_function('''() => {
            const r = document.querySelector('pipeline-workspace').shadowRoot;
            const stage = r.querySelector('.canvas-stage'), image = r.querySelector('#drawingCanvas');
            const s = stage.getBoundingClientRect(), i = image.getBoundingClientRect();
            return i.width > 0 && i.height > 0 && i.left >= s.left && i.top >= s.top && i.right <= s.right && i.bottom <= s.bottom;
        }''')
        def assert_fit():
            measurements = row.evaluate('''host => {
                const r = host.shadowRoot, stage = r.querySelector('.canvas-stage'), dialog = r.querySelector('#canvasDialog');
                const image = r.querySelector('#drawingCanvas').getBoundingClientRect(), box = stage.getBoundingClientRect();
                return {image: image.toJSON(), box: box.toJSON(), sw: stage.scrollWidth, cw: stage.clientWidth, sh: stage.scrollHeight, ch: stage.clientHeight,
                    dialog: dialog.getBoundingClientRect().toJSON(), dh: dialog.scrollHeight, dch: dialog.clientHeight};
            }''')
            image, box, dialog = measurements['image'], measurements['box'], measurements['dialog']
            assert image['left'] >= box['left'] and image['right'] <= box['right']
            assert image['top'] >= box['top'] and image['bottom'] <= box['bottom']
            assert measurements['sw'] <= measurements['cw'] + 1 and measurements['sh'] <= measurements['ch'] + 1
            assert measurements['dh'] <= measurements['dch'] + 1
            assert dialog['y'] >= 0 and dialog['bottom'] <= page.viewport_size['height']
            assert abs(image['width'] / image['height'] - image_size[0] / image_size[1]) < .01
        assert_fit()
        row.locator('#canvasZoom').select_option('2')
        row.locator('#canvasZoom').select_option('1')
        assert_fit()
        page.set_viewport_size({'width': min(1000, viewport[0]), 'height': max(600, viewport[1] - 100)})
        page.wait_for_timeout(150)
        assert_fit()
        assert not errors
        browser.close()


def test_ctrl_temporarily_selects_and_fonts_palette_survive_submission():
    import json
    playwright = pytest.importorskip('playwright.sync_api')
    url = os.environ['WORKBENCH_BROWSER_URL']
    bootstrap = httpx.get(url + '/api/bootstrap', timeout=60).json()
    bootstrap.update(pipelines=[next(p for p in bootstrap['pipelines'] if p['name'] == 'demo')], gpus=[], jobs=[])
    posts = []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=runtime.chromium.executable_path, headless=True, args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1366, 'height': 768})
        page.add_init_script('''
            const create = URL.createObjectURL.bind(URL);
            URL.createObjectURL = blob => { if (blob.type === 'application/json') window.lastCanvasExport = blob; return create(blob); };
            const click = HTMLAnchorElement.prototype.click;
            HTMLAnchorElement.prototype.click = function() { if (this.download !== 'canvas-instruction.json') return click.call(this); };
        ''')
        errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        page.route('**/api/bootstrap', lambda route: route.fulfill(json=bootstrap))
        def capture(route):
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={'id': 'font-test', 'status': 'completed', 'progress': 1, 'total': 1, 'completed': 1, 'results': [], 'active': {}, 'errors': []})
        page.route('**/api/jobs', capture)
        page.goto(url, wait_until='networkidle')
        row = page.locator('pipeline-workspace').first
        row.locator('#taskType').select_option('CanvasEdit')
        row.locator('#imageInput').set_input_files(str(BENCHMARK_ROOT / 'canvas_multi_object_v1/01-cat-dog-swap/source.png'))
        row.locator('[data-edit-canvas]').click()
        canvas = row.locator('#drawingCanvas')
        def move(x,y):
            b=canvas.bounding_box(); page.mouse.move(b['x']+x*b['width'],b['y']+y*b['height'])
        def click(x,y):
            move(x,y); page.mouse.down(); page.mouse.up()
        def export():
            row.locator('#canvasExport').click()
            return json.loads(page.evaluate('window.lastCanvasExport.text()'))
        row.locator('[data-canvas-tool="rect"]').click()
        move(.1,.15); page.mouse.down(); move(.32,.38); page.mouse.up()
        row.locator('[data-canvas-tool="arrow"]').click()
        page.keyboard.down('Control'); click(.2,.24)
        playwright.expect(row.locator('#canvasSelectionCount')).to_have_text('1 个标注 · 已选 1')
        move(.2,.24); page.mouse.down(); move(.25,.29); page.mouse.up(); page.keyboard.up('Control')
        assert export()['annotations'][0]['points'][0] == pytest.approx([.15,.2],abs=.003)
        playwright.expect(row.locator('[data-canvas-tool="arrow"]')).to_have_attribute('aria-pressed','true')
        page.keyboard.down('Control'); click(.85,.8); page.keyboard.up('Control')
        assert len(export()['annotations']) == 1
        playwright.expect(row.locator('#canvasSelectionCount')).to_have_text('1 个标注 · 已选 0')
        page.keyboard.down('Control'); move(.05,.05); page.mouse.down(); move(.5,.5); page.mouse.up(); page.keyboard.up('Control')
        playwright.expect(row.locator('#canvasSelectionCount')).to_have_text('1 个标注 · 已选 1')
        move(.37,.3); page.mouse.down(); move(.55,.45); page.mouse.up()
        assert len(export()['annotations']) == 2
        row.locator('[data-canvas-tool="text"]').click()
        row.locator('[data-canvas-color="#2563eb"]').click()
        playwright.expect(row.locator('#canvasColor')).to_have_value('#2563eb')
        row.locator('#canvasFontFamily').select_option('serif')
        assert page.evaluate('''async () => (await document.fonts.load('30px "Canvas Serif"')).length''') > 0
        click(.58,.62)
        text=row.locator('#canvasInlineText');text.fill('移动猫和狗 → swap')
        playwright.expect(text).to_have_css('font-family','"Canvas Serif", serif')
        playwright.expect(text).to_have_css('color','rgb(37, 99, 235)')
        # Changing settings while typing must preserve the selected value when text is committed.
        row.locator('#canvasFontFamily').select_option('handwriting')
        assert page.evaluate('''async () => (await document.fonts.load('30px "Canvas Handwriting"')).length''') > 0
        doc=export(); assert doc['annotations'][2]['font_family']=='handwriting'
        assert doc['annotations'][2]['color']=='#2563eb'
        row.locator('[data-canvas-tool="text"]').click()
        page.keyboard.down('Control');click(.60,.635);page.keyboard.up('Control')
        playwright.expect(text).not_to_be_visible()
        playwright.expect(row.locator('#canvasSelectionCount')).to_have_text('3 个标注 · 已选 1')
        row.locator('#canvasApply').click()
        row.locator('#saveImagesInput').uncheck()
        row.locator('#runBtn').click()
        playwright.expect(row.locator('#runBtn')).to_be_enabled(timeout=20000)
        assert len(posts)==1
        annotations=posts[0]['custom_samples'][0]['extra']['canvas']['annotations']
        assert len(annotations)==3 and annotations[2]['font_family']=='handwriting'
        assert annotations[2]['color']=='#2563eb'
        assert not errors,errors
        browser.close()
