"""The supplied SVG, board-wide styling, persistence and exported colors agree."""
import base64
import io
import os
from pathlib import Path
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from src.data.result_catalog import ResultCatalog
from src.tools.canvas_store import CanvasLayout, CanvasStore
from src.utils.paths import STATIC_ROOT
from src.web.canvas_board import canvas_board_router

pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires workbench and Chromium")


def test_reference_bulb_color_and_size_autosave_export_and_reload(tmp_path):
    from playwright.sync_api import sync_playwright, expect

    icon = ET.parse(STATIC_ROOT / "icons/relighting-bulb.svg").getroot()
    icon.attrib.update({"id": "light-bulb", "width": "176", "height": "176", "x": "168", "y": "124.65",
                        "data-anchor-x": "256", "data-anchor-y": "200"})
    assert len(icon) == 6
    pixels = io.BytesIO(); Image.new("RGB", (512, 640), "#334455").save(pixels, format="PNG")
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="512" height="640" viewBox="0 0 512 640">'
           '<image width="512" height="640" href="data:image/png;base64,' + base64.b64encode(pixels.getvalue()).decode() + '"/>'
           + ET.tostring(icon, encoding="unicode") + '</svg>')
    store = CanvasStore(tmp_path / "boards")
    board = store.create(CanvasLayout.model_validate({"title": "灯泡颜色测试", "rows": [{"cells": [
        {"kind": "image", "url": "/files/output/test-bulb.svg"},
        {"kind": "image", "url": "/files/output/test-bulb.svg"}]}]}))
    app = FastAPI(); app.include_router(canvas_board_router(store, ResultCatalog(tmp_path / "gen", tmp_path / "benchmarks")))
    with TestClient(app) as client, sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1600, "height": 1100}); errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        def route_api(route):
            path = urlsplit(route.request.url)
            response = client.request(route.request.method, path.path + ("?" + path.query if path.query else ""),
                content=route.request.post_data or None, headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type="application/json")
        page.route("**/api/canvas/**", route_api)
        page.route("**/files/output/test-bulb.svg*", lambda route: route.fulfill(body=svg, content_type="image/svg+xml"))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + board["id"], wait_until="networkidle")
        page.get_by_role("tab", name="任务工具").click()
        expect(page.locator("#boardBulbSize")).to_have_value("80")
        page.wait_for_function('Array.from(document.querySelectorAll(".board-row img")).every(i=>i.src.startsWith("blob:")&&i.complete&&i.naturalWidth>0)')
        initial_svg = ET.fromstring(page.locator(".board-row img").first.evaluate("async i => await (await fetch(i.src)).text()"))
        initial_bulb = initial_svg.find(".//*[@id='light-bulb']")
        assert initial_bulb.get("width") == initial_bulb.get("height") == "80"
        assert initial_bulb.get("data-anchor-x") == "256" and initial_bulb.get("data-anchor-y") == "200"
        page.locator("#boardBulbColor").evaluate("e => {e.value='#22cc88';e.dispatchEvent(new Event('change',{bubbles:true}));}")
        page.locator("#boardBulbSize").select_option("224")
        expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        page.wait_for_function('Array.from(document.querySelectorAll(".board-row img")).every(i=>i.src.startsWith("blob:")&&i.complete&&i.naturalWidth>0)')
        for cell in store.read(board["id"])["rows"][0]["cells"]:
            assert cell["provenance"]["bulb_color"] == "#22cc88" and cell["provenance"]["bulb_size"] == "224"
        rendered = page.locator(".board-row img").first.evaluate("async i => await (await fetch(i.src)).text()")
        output_svg = ET.fromstring(rendered)
        bulb = output_svg.find(".//*[@id='light-bulb']")
        assert bulb.get("width") == bulb.get("height") == "224"
        assert [path.get("d") for path in bulb] == [path.get("d") for path in icon]
        assert bulb.find(".//*[@data-bulb-color]").get("fill") == "#22cc88"
        assert output_svg.find("{http://www.w3.org/2000/svg}image").get("href").split(",", 1)[1] == base64.b64encode(pixels.getvalue()).decode()
        page.locator("#exportBoardBtn").click()
        page.locator("#exportImageHeight").select_option("512")
        expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        with page.expect_download() as event: page.locator("#downloadBoardBtn").click()
        output = tmp_path / "green-bulbs.png"; event.value.save_as(output)
        with Image.open(output) as image:
            rgb = np.asarray(image.convert("RGB"))
            assert np.sum(np.all(rgb == (34, 204, 136), axis=-1)) > 1000
        page.locator("#closeBoardExportBtn").click()
        page.reload(wait_until="networkidle")
        expect(page.locator("#boardBulbColor")).to_have_value("#22cc88")
        expect(page.locator("#boardBulbSize")).to_have_value("224")
        assert not errors, errors
        browser.close()
