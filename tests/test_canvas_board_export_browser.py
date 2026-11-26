"""Validate the downloaded image pixels, not a screenshot of editor controls."""
import io
import os
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from src.data.result_catalog import ResultCatalog
from src.tools.canvas_store import CanvasLayout, CanvasStore
from src.web.canvas_board import canvas_board_router

pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires workbench and Chromium")


def test_export_blank_slot_text_autosaves_and_downloads_without_captions(tmp_path):
    from playwright.sync_api import sync_playwright, expect

    pixels = io.BytesIO(); Image.new("RGB", (410, 512), "red").save(pixels, format="PNG")
    store = CanvasStore(tmp_path / "boards")
    board = store.create(CanvasLayout.model_validate({"title": "模型名称", "rows": [
        {"label": "不导出的行标题", "cells": [
            {"kind": "image", "url": "/files/output/red.png", "caption": "不导出的图注"},
            {"kind": "empty"}]},
        {"cells": [{"kind": "empty"}, {"kind": "empty"}]},
    ]}))
    cell_id = board["rows"][0]["cells"][1]["id"]
    app = FastAPI(); app.include_router(canvas_board_router(store, ResultCatalog(tmp_path / "gen", tmp_path / "benchmarks")))
    with TestClient(app) as client, sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1500, "height": 1050}); errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def route_api(route):
            url = urlsplit(route.request.url)
            response = client.request(route.request.method, url.path + ("?" + url.query if url.query else ""),
                content=route.request.post_data or None, headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type="application/json")

        page.route("**/api/canvas/**", route_api)
        page.route("**/files/output/red.png*", lambda route: route.fulfill(body=pixels.getvalue(), content_type="image/png"))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + board["id"], wait_until="networkidle")
        page.locator("#exportBoardBtn").click()
        page.locator("#exportImageHeight").select_option("512")
        editor = page.locator(f'.export-text-slot[data-cell-id="{cell_id}"] textarea')
        expect(editor).to_be_visible()
        assert editor.get_attribute("placeholder") is None
        editor.fill("IC-Light")
        expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        expect(page.locator("#exportIncludeText")).not_to_be_checked()
        assert page.locator("#boardExportPreview").evaluate("e=>[e.naturalWidth,e.naturalHeight]") == [838, 1042]
        saved = store.read(board["id"])
        assert [len(row["cells"]) for row in saved["rows"]] == [2, 2]
        assert saved["rows"][0]["cells"][1]["id"] == cell_id
        assert saved["rows"][0]["cells"][1]["kind"] == "text"
        assert saved["rows"][0]["cells"][1]["text"] == "IC-Light"
        assert saved["rows"][1]["cells"][0]["kind"] == "empty"
        with page.expect_download() as event: page.locator("#downloadBoardBtn").click()
        output = tmp_path / "model-label.png"; event.value.save_as(output)
        with Image.open(output).convert("RGB") as image:
            assert image.size == (838, 1042)
            assert image.getpixel((6, 6)) == (255, 0, 0)
            assert image.crop((6, 524, 416, 1036)).getextrema() == ((255, 255),) * 3
            label = image.crop((422, 6, 832, 518))
            assert label.getextrema()[0][0] < 100
            bounds = Image.eval(label.convert("L"), lambda value: 255 - value).getbbox()
            assert 180 < (bounds[0] + bounds[2]) / 2 < 230
            assert 220 < (bounds[1] + bounds[3]) / 2 < 290
        expect(page.locator("#boardExportSize")).to_contain_text("MB")
        page.locator("#exportQuality").select_option("0.68")
        expect(page.locator("#downloadBoardBtn")).to_have_text("下载 JPEG")
        expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        with page.expect_download() as event: page.locator("#downloadBoardBtn").click()
        assert event.value.suggested_filename.endswith(".jpg")
        jpeg = tmp_path / "model-label.jpg"; event.value.save_as(jpeg)
        with Image.open(jpeg) as image:
            assert image.format == "JPEG" and image.size == (838, 1042)
        mb = jpeg.stat().st_size / 1_000_000
        expect(page.locator("#boardExportSize")).to_have_text("< 0.01 MB" if mb < 0.01 else f"{mb:.2f} MB")
        page.locator("#exportQuality").select_option("png")
        expect(page.locator("#downloadBoardBtn")).to_have_text("下载 PNG")
        expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        editor.fill("")
        expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        with page.expect_download() as event: page.locator("#downloadBoardBtn").click()
        event.value.save_as(tmp_path / "cleared-label.png")
        with Image.open(tmp_path / "cleared-label.png").convert("RGB") as image:
            assert image.crop((422, 6, 832, 518)).getextrema() == ((255, 255),) * 3
        editor.fill("Qwen-Image-2.1\n人物打光")
        expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        page.locator("#closeBoardExportBtn").click()
        page.reload(wait_until="networkidle")
        expect(page.locator(".cell-text")).to_have_value("Qwen-Image-2.1\n人物打光")
        page.locator("#exportBoardBtn").click()
        expect(page.locator(f'.export-text-slot[data-cell-id="{cell_id}"] textarea')).to_have_value("Qwen-Image-2.1\n人物打光")
        expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        assert not errors, errors
        browser.close()


def test_export_compact_source_images_svg_bulb_and_clear_row_label(tmp_path):
    from playwright.sync_api import sync_playwright, expect

    assets = {}
    for name, size, color in [("red", (100, 200), "red"), ("green", (200, 200), "lime")]:
        buffer = io.BytesIO(); Image.new("RGB", size, color).save(buffer, format="PNG")
        assets[f"/files/output/{name}.png"] = (buffer.getvalue(), "image/png")
    assets["/files/output/bulb.svg"] = (b'<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100"><rect width="200" height="100" fill="blue"/><circle cx="50" cy="50" r="10" fill="yellow"/></svg>', "image/svg+xml")
    store = CanvasStore(tmp_path / "boards")
    board = store.create(CanvasLayout.model_validate({"title": "纯图导出", "rows": [
        {"label": "可删除的行说明", "cells": [
            {"kind": "image", "url": "/files/output/red.png", "caption": "不要导出标题"},
            {"kind": "empty"}, {"kind": "image", "url": "/files/output/green.png", "caption": "绿色"},
            {"kind": "text", "text": "独立文字格子"}]},
        {"label": "灯泡标记保留", "cells": [{"kind": "image", "url": "/files/output/bulb.svg", "caption": "带灯泡"}]},
        {"label": "空白说明行", "cells": [{"kind": "empty"}]},
    ]}))
    app = FastAPI()
    app.include_router(canvas_board_router(store, ResultCatalog(tmp_path / "gen", tmp_path / "benchmarks")))
    with TestClient(app) as client, sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        errors = []; page.on("pageerror", lambda error: errors.append(str(error)))
        def route_api(route):
            url = urlsplit(route.request.url)
            response = client.request(route.request.method, url.path + ("?" + url.query if url.query else ""),
                content=route.request.post_data or None, headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type="application/json")
        def route_image(route):
            body, kind = assets[urlsplit(route.request.url).path]
            route.fulfill(body=body, content_type=kind)
        page.route("**/api/canvas/**", route_api)
        page.route("**/files/**", route_image)
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + board["id"], wait_until="networkidle")
        page.get_by_role("textbox", name="第 1 行说明").fill("")
        expect(page.get_by_role("textbox", name="第 1 行说明")).to_have_value("")
        expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        saved = store.read(board["id"])
        assert saved["rows"][0]["label"] == "" and len(saved["rows"][0]["cells"]) == 4
        # Clear keeps the frame and caption; delete removes the actual cell.
        first_row = page.locator(".board-row").first
        first_row.locator(".board-cell").nth(2).focus()
        page.get_by_role("tab", name="单元格编辑").click()
        page.get_by_role("button", name="清空内容", exact=True).click()
        expect(first_row.locator(".board-cell")).to_have_count(4)
        expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        assert store.read(board["id"])["rows"][0]["cells"][2]["kind"] == "empty"
        assert store.read(board["id"])["rows"][0]["cells"][2]["caption"] == "绿色"
        assert store.read(board["id"])["rows"][0]["cells"][3]["kind"] == "text"
        page.keyboard.press("Control+z")
        first_row.locator(".board-cell").nth(2).focus()
        page.get_by_role("button", name="删除格子", exact=True).click()
        expect(first_row.locator(".board-cell")).to_have_count(3)
        expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        assert store.read(board["id"])["rows"][0]["cells"][2]["kind"] == "text"
        page.keyboard.press("Control+z")
        expect(first_row.locator(".board-cell")).to_have_count(4)
        # Insert a row between two existing rows, with the same number of blank slots.
        page.get_by_role("tab", name="表格编辑").click()
        page.get_by_role("button", name="下方添加行", exact=True).click()
        expect(page.locator(".board-row")).to_have_count(4)
        expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        inserted = store.read(board["id"])["rows"]
        assert len(inserted[1]["cells"]) == 4 and all(c["kind"] == "empty" for c in inserted[1]["cells"])
        assert inserted[2]["label"] == "灯泡标记保留"
        page.locator("#undoBoardBtn").click()
        expect(page.locator(".board-row")).to_have_count(3)
        page.locator("#exportBoardBtn").click()
        expect(page.locator("#exportIncludeText")).not_to_be_checked()
        page.locator("#exportImageHeight").select_option("512")
        expect(page.locator("#boardExportStatus")).to_have_text("1670 × 1560 像素 · 单图 410 × 512 · PNG")
        with page.expect_download() as event: page.locator("#downloadBoardBtn").click()
        download = event.value
        assert download.suggested_filename == "纯图导出.png"
        output = tmp_path / "export.png"; download.save_as(output)
        with Image.open(output) as image:
            assert image.size == (1670, 1560)
            assert image.getpixel((100, 50))[:3] == (255, 0, 0)  # No toolbar or row heading.
            assert image.getpixel((450, 100))[:3] == (255, 255, 255)  # The empty second slot is retained.
            assert image.getpixel((900, 100))[:3] == (0, 255, 0)
            assert image.getpixel((418, 100))[:3] == (255, 255, 255)  # Exactly the compact gap.
            assert image.getpixel((7, 50))[:3] == (255, 255, 255)  # Contain preserves the portrait aspect.
            assert image.getpixel((20, 710))[:3] == (0, 0, 255)
            assert image.getpixel((109, 780))[:3] == (255, 255, 0)  # SVG bulb survives export.
        page.locator("#exportFit").select_option("cover")
        expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        with page.expect_download() as event: page.locator("#downloadBoardBtn").click()
        event.value.save_as(tmp_path / "cover.png")
        with Image.open(tmp_path / "cover.png") as image:
            assert image.size == (1670, 1560)
            # Images with 1:2, 1:1 and 2:1 source ratios fill identical 410x512 frames.
            assert image.getpixel((6, 6))[:3] == image.getpixel((415, 517))[:3] == (255, 0, 0)
            assert image.getpixel((422, 6))[:3] == image.getpixel((831, 517))[:3] == (255, 255, 255)
            assert image.getpixel((838, 6))[:3] == image.getpixel((1247, 517))[:3] == (0, 255, 0)
            assert image.getpixel((6, 524))[:3] == image.getpixel((415, 1035))[:3] == (0, 0, 255)
        page.locator("#exportGap").select_option("0")
        expect(page.locator("#boardExportStatus")).to_have_text("1640 × 1536 像素 · 单图 410 × 512 · PNG")
        page.locator("#exportAspectRatio").select_option("1")
        expect(page.locator("#boardExportStatus")).to_have_text("2048 × 1536 像素 · 单图 512 × 512 · PNG")
        page.locator("#exportIncludeText").check()
        expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        page.locator("#closeBoardExportBtn").click()
        page.reload(wait_until="networkidle")
        expect(page.locator("[data-row-label]").first).to_be_hidden()
        assert not errors, errors
        browser.close()
