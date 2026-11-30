"""Real browser + isolated board API; never launches inference or edits user boards."""
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from src.data.result_catalog import ResultCatalog
from src.data.sample_identity import atomic_json
from src.data.schemas import SampleModel
from src.tools.canvas_store import CanvasLayout, CanvasStore
from src.web.canvas_board import canvas_board_router
from test_comparison import add_result

pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires workbench and Chromium")


def test_image_preview_only_shows_caption_model_and_prompt(tmp_path):
    from playwright.sync_api import sync_playwright, expect

    store = CanvasStore(tmp_path / "boards")
    private = {"role": "output", "raw_image_url": "/private/raw.png", "result_dir": "/private/result",
               "comparison_case": "private-case", "input_protocol": "private-protocol", "bulb_size": "176"}
    board = store.create(CanvasLayout.model_validate({"title": "精简图片详情", "rows": [{"cells": [
        {"kind": "image", "url": "/files/output/test.png", "caption": "右侧白光",
         "provenance": {**private, "pipeline": "qwen_image_2_1", "request": '{"prompt":"保持人物，右侧打光 <人物>","seed":12345}'}},
        {"kind": "image", "url": "/files/output/test.png", "caption": "左侧白光",
         "provenance": {**private, "pipeline": "ic_light", "prompt": "左侧打光", "request": "invalid-json"}},
        {"kind": "image", "url": "/files/output/landscape.png", "caption": "原始输入",
         "provenance": {**private, "request": "invalid-json"}},
    ]}]}))
    image = tmp_path / "test.png"; Image.new("RGB", (160, 240), "#bdc9d7").save(image)
    landscape = tmp_path / "landscape.png"; Image.new("RGB", (240, 120), "#bdc9d7").save(landscape)
    app = FastAPI(); app.include_router(canvas_board_router(store, ResultCatalog(tmp_path / "gen", tmp_path / "benchmarks")))
    with TestClient(app) as client, sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(); errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def route_api(route):
            url = urlsplit(route.request.url)
            response = client.request(route.request.method, url.path + ("?" + url.query if url.query else ""),
                                      content=route.request.post_data or None, headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type="application/json")

        page.route("**/api/canvas/**", route_api)
        page.route("**/files/output/test.png*", lambda route: route.fulfill(body=image.read_bytes(), content_type="image/png"))
        page.route("**/files/output/landscape.png*", lambda route: route.fulfill(body=landscape.read_bytes(), content_type="image/png"))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + board["id"], wait_until="networkidle")
        frames = page.locator(".cell-visual")
        assert frames.first.bounding_box()["height"] == pytest.approx(frames.last.bounding_box()["height"], abs=1)
        for frame in frames.all():
            coverage = frame.locator("img").evaluate("""image => {
                const ratio = image.naturalWidth / image.naturalHeight;
                const frameRatio = image.clientWidth / image.clientHeight;
                return Math.min(ratio / frameRatio, frameRatio / ratio);
            }""")
            assert coverage > 0.55
        expect(page.locator(".row-cells")).to_have_css("column-gap", "4px")
        expected = [("右侧白光", "保持人物，右侧打光 <人物>"), ("左侧白光", "左侧打光"), ("原始输入", "")]
        for index, (caption, prompt) in enumerate(expected):
            page.locator(".board-row img").nth(index).click()
            expect(page.locator("#boardImageDialog")).to_be_visible()
            expect(page.locator("#boardImageDetails > p").first).to_have_text(caption)
            details = page.locator("#boardImageDetails .display-prompt-text")
            if prompt:
                expect(details).to_have_text(prompt)
                expect(details.locator("*")).to_have_count(0)
            else:
                expect(details).to_have_count(0)
            page.locator("#closeBoardImageBtn").click()
        assert store.read(board["id"]) == board
        assert not errors, errors
        browser.close()


def test_canvas_ribbon_moves_copies_and_saves_shortcuts(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    store = CanvasStore(tmp_path / "boards")
    board = store.create(CanvasLayout.model_validate({"rows": [{"cells": [{}, {}]}, {"cells": [{}]}]}))
    app = FastAPI()
    app.include_router(canvas_board_router(store, ResultCatalog(tmp_path / "gen", tmp_path / "benchmarks")))
    with TestClient(app) as client, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1440, "height": 1050})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def route_api(route):
            url = urlsplit(route.request.url)
            response = client.request(route.request.method, url.path + ("?" + url.query if url.query else ""),
                                      content=route.request.post_data or None, headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type=response.headers.get("content-type", "application/json"))

        page.route("**/api/canvas/**", route_api)
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + board["id"], wait_until="networkidle")
        rows = page.locator(".board-row")
        first = rows.first.locator(".board-cell").first
        original_id = first.get_attribute("data-cell")
        original = page.locator(f'[data-cell="{original_id}"]')
        column_label = page.locator('[data-column-label="0"]')
        add_column_label = page.get_by_role("button", name="添加列名")
        delete_column_label = page.get_by_role("button", name="删除列名")
        playwright.expect(column_label).to_be_hidden()
        playwright.expect(add_column_label).to_be_disabled()
        first.focus()
        add_column_label.click()
        playwright.expect(column_label).to_be_focused()
        column_label.press("Escape")
        playwright.expect(column_label).to_be_hidden()
        add_column_label.click()
        column_label.fill("模型结果")
        column_label.press("Enter")
        playwright.expect(column_label).to_be_visible()
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        assert store.read(board["id"])["column_labels"][0] == "模型结果"
        delete_column_label.click()
        playwright.expect(column_label).to_be_hidden()
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        assert store.read(board["id"])["column_labels"][0] == ""
        playwright.expect(first.locator(".cell-caption")).to_have_css("text-align", "center")
        playwright.expect(rows.first.locator("[data-row-label]")).to_have_css("text-align", "center")
        playwright.expect(first.locator(".cell-caption")).to_be_hidden()
        playwright.expect(rows.first.locator("[data-row-label]")).to_be_hidden()
        playwright.expect(page.get_by_role("tab", name="任务工具")).to_have_count(0)
        playwright.expect(page.locator(".row-toolbar")).to_have_count(0)

        first.focus()
        page.get_by_role("tab", name="单元格编辑").click()
        page.get_by_role("button", name="添加行说明").click()
        label = rows.first.locator("[data-row-label]")
        label.fill("对照说明")
        heading = rows.first.locator(".row-heading")
        box = heading.locator(".row-label-box")
        initial_width = box.bounding_box()["width"]

        def drag(gesture, dx, dy):
            handle = heading.locator(f'[data-label-gesture="{gesture}"]')
            coords = handle.bounding_box()
            x, y = coords["x"] + coords["width"] / 2, coords["y"] + coords["height"] / 2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + dx, y + dy, steps=4)
            page.mouse.up()

        drag("east", -244, 0)
        assert box.bounding_box()["width"] == pytest.approx(initial_width - 244, abs=1)
        drag("move", 244, 32)
        drag("south", 0, 32)
        assert box.bounding_box()["height"] == pytest.approx(64, abs=1)
        assert box.bounding_box()["x"] == pytest.approx(rows.first.locator(".board-cell").nth(1).bounding_box()["x"], abs=1)
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        assert store.read(board["id"])["rows"][0]["label_box"] == {"column": 1, "columns": 1, "offset": 1, "lines": 2}
        first.focus()
        page.get_by_role("button", name="添加格子标题").click()
        first.locator(".cell-caption").fill("首格标题")
        first.focus()
        page.get_by_role("tab", name="表格编辑").click()

        first.get_by_role("button", name="添加格子内容").click()
        first.get_by_role("button", name="写文字").click()
        original.locator("textarea").fill("说明")
        original.locator("textarea").press("ArrowDown")
        playwright.expect(rows.first.locator(f'[data-cell="{original_id}"]')).to_have_count(1)
        original.locator("textarea").press("Escape")
        page.keyboard.press("Control+c")
        rows.nth(1).locator(".board-cell").first.focus()
        page.keyboard.press("Control+v")
        playwright.expect(rows.nth(1).locator(".cell-text")).to_have_value("说明")
        assert rows.nth(1).locator(".board-cell").first.get_attribute("data-cell") != original_id
        original.focus()
        page.keyboard.press("ArrowRight")
        assert rows.first.locator(".board-cell").nth(1).get_attribute("data-cell") == original_id
        page.keyboard.press("ArrowDown")
        assert rows.nth(1).locator(".board-cell").nth(1).get_attribute("data-cell") == original_id
        page.keyboard.press("ArrowUp")
        assert rows.first.locator(".board-cell").nth(1).get_attribute("data-cell") == original_id
        page.keyboard.press("Control+z")
        assert rows.nth(1).locator(".board-cell").nth(1).get_attribute("data-cell") == original_id

        page.get_by_role("button", name="左边添加列").click()
        for row in rows.all():
            playwright.expect(row.locator(".board-cell")).to_have_count(3)
        page.get_by_role("button", name="右边添加列").click()
        for row in rows.all():
            playwright.expect(row.locator(".board-cell")).to_have_count(4)
        page.get_by_role("button", name="删除列", exact=True).click()
        for row in rows.all():
            playwright.expect(row.locator(".board-cell")).to_have_count(3)
        page.get_by_role("button", name="上方添加行").click()
        playwright.expect(rows).to_have_count(3)
        page.keyboard.press("Control+Shift+Enter")
        playwright.expect(rows).to_have_count(4)
        page.keyboard.press("Control+Shift+Backspace")
        playwright.expect(rows).to_have_count(3)
        page.get_by_role("button", name="删除行").click()
        playwright.expect(rows).to_have_count(2)

        page.get_by_role("tab", name="设置").click()
        page.get_by_role("button", name="快捷键", exact=True).click()
        binding = page.get_by_role("textbox", name="复制格子快捷键")
        binding.press("Control+v")
        playwright.expect(page.locator("#boardShortcutStatus")).to_contain_text("已用于")
        binding.press("Control+Shift+y")
        playwright.expect(binding).to_have_value("Ctrl+Shift+Y")
        page.get_by_role("button", name="完成", exact=True).click()
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        page.reload(wait_until="networkidle")
        page.get_by_role("tab", name="设置").click()
        page.get_by_role("button", name="快捷键", exact=True).click()
        playwright.expect(binding).to_have_value("Ctrl+Shift+Y")
        page.get_by_role("button", name="恢复默认").click()
        playwright.expect(binding).to_have_value("Ctrl+C")
        assert not errors, errors
        browser.close()


def test_canvas_mixed_cells_ragged_rows_drag_save_and_conflict(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    root, benchmarks = tmp_path / "output/gen", tmp_path / "benchmarks"
    image = benchmarks / "example/input.png"
    image.parent.mkdir(parents=True)
    Image.new("RGB", (160, 120), "#bdc9d7").save(image)
    atomic_json(image.parent / "manifest.json", {"samples": [{"id": "a", "task_type": "TI2I", "prompt": "source", "input_images": ["input.png"]}]})
    sample = SampleModel(id="a", task_type="TI2I", prompt="source", input_images=[str(image)])
    add_result(root, "method", "001", sample, "benchmark:example", config="full")
    add_result(root, "method", "002", sample, "benchmark:example", config="without_a")
    add_result(root, "other", "003", sample, "benchmark:example")
    add_result(root, "unrelated", "004", sample, "benchmark:elsewhere")
    store = CanvasStore(tmp_path / "boards")
    app = FastAPI()
    app.include_router(canvas_board_router(store, ResultCatalog(root, benchmarks)))
    with TestClient(app) as client, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1050})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def route_api(route):
            url = urlsplit(route.request.url)
            response = client.request(route.request.method, url.path + ("?" + url.query if url.query else ""), content=route.request.post_data or None,
                                      headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type=response.headers.get("content-type", "application/json"))

        page.route("**/canvas", route_api)
        page.route("**/api/canvas/**", route_api)
        page.route("**/api/uploads", lambda route: route.fulfill(json={"url": "/files/output/.uploads/test.png", "path": ".uploads/test.png"}))
        page.route("**/files/**", lambda route: route.fulfill(body=image.read_bytes(), content_type="image/png"))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas", wait_until="networkidle")
        rows = page.locator(".board-row")
        playwright.expect(rows).to_have_count(2)
        playwright.expect(rows.nth(0).locator(".board-cell")).to_have_count(3)
        playwright.expect(rows.nth(1).locator(".board-cell")).to_have_count(2)
        page.locator("#boardTitle").fill("输入、消融和方法自由混排")
        rows.nth(0).locator(".cell-empty").nth(0).click()
        page.locator("#assetKind").select_option("benchmark")
        page.locator("#assetBenchmark").select_option("example")
        playwright.expect(page.locator(".asset-item")).to_have_count(1)
        page.locator(".asset-item").first.click()
        rows.nth(0).locator(".cell-empty").nth(0).click()
        page.locator("#assetKind").select_option("output")
        playwright.expect(page.locator("#assetPipeline option")).to_have_text(["全部方法", "method", "other"])
        page.locator("#assetPipeline").select_option("method")
        page.locator("#assetConfig").select_option("without_a")
        playwright.expect(page.locator(".asset-item")).to_have_count(1)
        playwright.expect(page.locator(".asset-item")).to_contain_text("without_a")
        page.locator(".asset-item").click()
        rows.nth(0).locator(".cell-empty").click()
        page.locator("#assetPipeline").select_option("other")
        playwright.expect(page.locator(".asset-item")).to_contain_text("other")
        page.locator(".asset-item").click()
        # Add a text cell and an uploaded image after the two original slots.
        rows.nth(1).locator('[data-action="cell-add"]').click()
        page.get_by_role("tab", name="单元格编辑").click()
        page.locator("#addTextBtn").click()
        page.locator(".cell-text").fill("消融说明：去掉模块 A\n每行都不需要固定含义")
        rows.nth(1).locator('[data-action="cell-add"]').click()
        page.locator("#boardUpload").set_input_files(str(image))
        playwright.expect(rows.nth(1).locator("img")).to_have_count(1)
        # Drag a result across rows; the destination gets one more cell.
        rows.nth(0).locator(".cell-drag").nth(2).drag_to(rows.nth(1).locator(".row-add-cell"))
        playwright.expect(rows.nth(0).locator(".board-cell")).to_have_count(2)
        playwright.expect(rows.nth(1).locator(".board-cell")).to_have_count(5)
        page.keyboard.press("Control+z")
        playwright.expect(rows.nth(0).locator(".board-cell")).to_have_count(3)
        playwright.expect(rows.nth(1).locator(".board-cell")).to_have_count(4)
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        board_id = page.url.split("#")[1]
        saved = store.read(board_id)
        assert saved["rows"][0]["cells"][0]["provenance"]["role"] == "input"
        assert saved["rows"][0]["cells"][1]["provenance"]["config_name"] == "without_a"
        assert saved["rows"][1]["cells"][0]["kind"] == "empty"
        assert saved["rows"][1]["cells"][2]["kind"] == "text"
        page.reload(wait_until="networkidle")
        playwright.expect(page.locator(".cell-text")).to_contain_text("消融说明")
        playwright.expect(rows.nth(1).locator(".board-cell")).to_have_count(4)
        rows.nth(0).locator("img").first.click()
        playwright.expect(page.locator("#boardImageDialog")).to_be_visible()
        page.locator("#closeBoardImageBtn").click()
        page.locator("#copyBoardBtn").click()
        playwright.expect(page.locator("#boardSelect option")).to_have_count(2)
        original_id, copy_id = board_id, page.url.split("#")[1]
        assert copy_id != original_id
        # Another client saves first: autosave recovers to a copy, preserving both.
        external = store.read(copy_id)
        store.save(copy_id, CanvasLayout.model_validate({**external, "title": "另一页面的版本"}), external["revision"])
        page.locator("#boardTitle").fill("本页未保存的版本")
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存为恢复副本")
        assert store.read(copy_id)["title"] == "另一页面的版本"
        playwright.expect(page.locator("#boardSelect option")).to_have_count(3)
        playwright.expect(page.locator("#boardTitle")).to_have_value("本页未保存的版本 · 自动恢复")
        recovery_id = page.url.split("#")[1]
        assert recovery_id not in {original_id, copy_id}
        assert store.read(recovery_id)["rows"] == external["rows"]
        page.locator("#boardSelect").select_option(copy_id)
        playwright.expect(page.locator("#boardTitle")).to_have_value("另一页面的版本")
        playwright.expect(page.locator("#boardError")).not_to_be_visible()
        rows.nth(0).locator(".board-cell").first.focus()
        page.locator("#boardUpload").set_input_files([str(image), str(image)])
        playwright.expect(rows.nth(0).locator(".board-cell")).to_have_count(4)
        playwright.expect(rows.nth(1).locator(".board-cell")).to_have_count(4)
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        latest = store.create(CanvasLayout(title="另一页面新增的画布"))
        requests = []
        page.on("request", lambda request: requests.append((request.method, urlsplit(request.url).path)))
        page.once("dialog", lambda dialog: dialog.accept())
        page.locator("#boardTitle").fill("删除前尚未保存")
        page.get_by_role("button", name="删除画布").click()
        chooser = page.locator("#boardSelect")
        playwright.expect(chooser).to_have_value(latest["id"])
        playwright.expect(chooser.locator(f'option[value="{copy_id}"]')).to_have_count(0)
        playwright.expect(page.locator("#boardTitle")).to_have_value(latest["title"])
        assert [request for request in requests if request[1].startswith("/api/canvas/boards")] == [
            ("DELETE", f"/api/canvas/boards/{copy_id}"),
        ]
        for other in store.list_boards():
            if other["id"] != latest["id"]:
                store.delete(other["id"], other["revision"])
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="删除画布").click()
        playwright.expect(chooser.locator("option")).to_have_count(1)
        playwright.expect(chooser.locator(f'option[value="{latest["id"]}"]')).to_have_count(0)
        playwright.expect(page.locator("#boardTitle")).to_have_value("未命名 Canvas")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errors, errors
        browser.close()


def test_canvas_moves_noncontiguous_rows_and_ragged_columns(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    store = CanvasStore(tmp_path / "boards")
    board = store.create(CanvasLayout.model_validate({"column_labels": ["样本", "原图", "结果 A", "结果 B"], "rows": [
        {"cells": [{"kind": "text", "text": "A"}, {}, {}, {}]},
        {"cells": [{"kind": "text", "text": "B"}, {}]},
        {"cells": [{}, {}, {}, {}]},
        {"cells": [{}, {}, {}, {}]},
    ]}))
    app = FastAPI()
    app.include_router(canvas_board_router(store, ResultCatalog(tmp_path / "gen", tmp_path / "benchmarks")))
    with TestClient(app) as client, playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1050})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def route_api(route):
            url = urlsplit(route.request.url)
            response = client.request(route.request.method, url.path + ("?" + url.query if url.query else ""),
                                      content=route.request.post_data or None, headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type=response.headers.get("content-type", "application/json"))

        page.route("**/api/canvas/**", route_api)
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + board["id"], wait_until="networkidle")
        rows = page.locator(".board-row")
        labels = page.locator("[data-column-label]")
        playwright.expect(labels.first).to_have_value("样本")
        labels.first.fill("样本文本")
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        page.reload(wait_until="networkidle")
        playwright.expect(labels.first).to_have_value("样本文本")
        text = rows.first.locator(".cell-text")
        playwright.expect(text).to_have_css("text-align", "center")
        top, height, parent_top, parent_height = text.evaluate("""field => {
            const rect = field.getBoundingClientRect(), parent = field.parentElement.getBoundingClientRect();
            return [rect.top, rect.height, parent.top, parent.height];
        }""")
        assert top + height / 2 == pytest.approx(parent_top + parent_height / 2, abs=1)
        assert text.get_attribute("placeholder") is None
        original = [row["id"] for row in board["rows"]]
        for axis in ("行", "列"):
            selector = page.get_by_role("button", name=f"选择第 1 {axis}")
            selector.click()
            playwright.expect(selector).to_have_attribute("aria-pressed", "true")
            selector.click()
            playwright.expect(selector).to_have_attribute("aria-pressed", "false")
        page.get_by_role("button", name="选择第 1 行").click()
        page.get_by_role("button", name="选择第 3 行").click(modifiers=["Control"])
        page.keyboard.press("ArrowDown")
        assert rows.evaluate_all("rows => rows.map(row => row.dataset.row)") == [original[i] for i in (1, 0, 3, 2)]
        playwright.expect(page.get_by_role("button", name="选择第 2 行")).to_have_attribute("aria-pressed", "true")
        playwright.expect(page.get_by_role("button", name="选择第 4 行")).to_have_attribute("aria-pressed", "true")
        page.get_by_role("button", name="选择第 1 列").click()
        page.get_by_role("button", name="选择第 3 列").click(modifiers=["Control"])
        page.get_by_role("button", name="整列右移").click()
        assert labels.evaluate_all("inputs => inputs.map(input => input.value)") == ["原图", "样本文本", "结果 B", "结果 A"]
        playwright.expect(rows.first.locator(".board-cell").nth(1).locator("textarea")).to_have_value("B")
        playwright.expect(rows.nth(1).locator(".board-cell").nth(1).locator("textarea")).to_have_value("A")
        playwright.expect(page.get_by_role("button", name="选择第 4 列")).to_have_attribute("aria-pressed", "true")
        page.keyboard.press("Control+z")
        playwright.expect(rows.first.locator(".board-cell").first.locator("textarea")).to_have_value("B")
        playwright.expect(labels.first).to_have_value("样本文本")
        page.get_by_role("button", name="选择第 1 列").click()
        page.keyboard.press("Control+c")
        page.keyboard.press("Control+v")
        playwright.expect(labels.nth(1)).to_have_value("样本文本")
        playwright.expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        assert store.read(board["id"])["column_labels"] == ["样本文本", "样本文本", "原图", "结果 A", "结果 B"]

        page.locator("#exportBoardBtn").click()
        playwright.expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        preview = page.locator("#boardExportPreview")
        page.wait_for_function('document.querySelector("#boardExportPreview").height > 1')
        with_titles = preview.evaluate("canvas => canvas.height")
        page.locator("#exportColumnLabels").uncheck()
        playwright.expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        page.wait_for_function('height => { const canvas = document.querySelector("#boardExportPreview"); return canvas.height > 1 && canvas.height < height; }', arg=with_titles)
        assert preview.evaluate("canvas => canvas.height") < with_titles
        assert not errors, errors
        browser.close()
