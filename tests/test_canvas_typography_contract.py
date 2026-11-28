"""Typography must survive saves and agree between the editor and PNG export."""
import io
import os
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from src.data.result_catalog import ResultCatalog
from src.tools.canvas_store import CanvasLayout, CanvasStore
from src.web.canvas_board import canvas_board_router


def test_text_styles_roundtrip_old_layouts_and_validation(tmp_path):
    old = CanvasLayout.model_validate({"title": "old", "rows": [{"label": "old", "cells": [{"caption": "old"}]}]})
    assert old.text_styles.caption.font_size == 12
    assert old.text_styles.column_label.font_size == 12
    layout = CanvasLayout.model_validate({"title": "styled", "text_styles": {"caption": {"align": "center", "font_size": 22, "font_family": "serif"}},
        "rows": [{"label": "标题", "row_label_style": {"align": "center", "font_size": 28, "font_family": "sans"},
                  "cells": [{"kind": "text", "text": "说明", "text_style": {"align": "right", "font_size": 32, "font_family": "handwriting"}}]}]})
    store = CanvasStore(tmp_path / "boards")
    saved = store.create(layout)
    restored = CanvasStore(store.root).read(saved["id"])
    assert restored["text_styles"]["caption"]["align"] == "center"
    assert restored["rows"][0]["row_label_style"]["font_size"] == 28
    assert restored["rows"][0]["cells"][0]["text_style"]["font_family"] == "handwriting"
    for invalid in ({"font_size": 1000}, {"align": "invalid"}, {"font_family": '";color:red'}):
        with pytest.raises(ValidationError):
            CanvasLayout.model_validate({"text_styles": {"caption": invalid}})


@pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires workbench and Chromium")
def test_typography_editor_saved_layout_and_export_positions(tmp_path):
    from playwright.sync_api import sync_playwright, expect
    store = CanvasStore(tmp_path / "boards")
    board = store.create(CanvasLayout.model_validate({"title": "Typography test", "column_labels": ["MODEL"], "rows": [
        {"label": "ROW", "cells": [{"kind": "image", "url": "/files/output/test-white.png", "caption": "CAPTION"}, {"kind": "text", "text": "BODY"}]},
        {"label": "SHORT", "cells": [{"caption": "SECOND"}]}]}))
    app = FastAPI()
    app.include_router(canvas_board_router(store, ResultCatalog(tmp_path / "gen", tmp_path / "benchmarks")))
    buffer = io.BytesIO(); Image.new("RGB", (64, 64), "white").save(buffer, format="PNG")
    with TestClient(app) as client, sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1050})
        errors = []; page.on("pageerror", lambda error: errors.append(str(error)))
        def route_api(route):
            url = urlsplit(route.request.url)
            response = client.request(route.request.method, url.path + ("?" + url.query if url.query else ""), content=route.request.post_data or None, headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type=response.headers.get("content-type", "application/json"))
        page.route("**/api/canvas/**", route_api)
        page.route("**/files/output/test-white.png", lambda route: route.fulfill(body=buffer.getvalue(), content_type="image/png"))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + board["id"], wait_until="networkidle")
        page.get_by_role("tab", name="单元格编辑").click()
        page.locator("#boardTextScope").select_option("column_label")
        page.locator("#boardTextSize").fill("16"); page.locator("#boardTextSize").press("Tab")
        expect(page.locator("[data-column-label]").first).to_have_css("font-size", "16px")
        page.locator("#boardTextScope").select_option("caption")
        page.locator('[data-text-align="center"]').click()
        page.locator("#boardTextFont").select_option("serif")
        page.locator("#boardTextSize").fill("22"); page.locator("#boardTextSize").press("Tab")
        expect(page.locator(".cell-caption").first).to_have_css("text-align", "center")
        expect(page.locator(".cell-caption").first).to_have_css("font-size", "22px")
        page.locator("#boardTextScope").select_option("row_label")
        page.locator('[data-text-align="center"]').click()
        page.locator("#boardTextSize").fill("28"); page.locator("#boardTextSize").press("Tab")
        row = page.locator(".board-row").first
        title = row.locator("[data-row-label]")
        expect(title).to_have_css("text-align", "center")
        first, last = row.locator(".board-cell").first.bounding_box(), row.locator(".board-cell").last.bounding_box()
        title_box = title.bounding_box()
        assert abs((title_box["x"] + title_box["width"] / 2) - (first["x"] + last["x"] + last["width"]) / 2) < 2
        page.locator(".cell-text").click()
        expect(page.locator("#boardTextScope")).to_have_value("selected")
        page.locator('[data-text-align="center"]').click()
        page.locator("#boardTextFont").select_option("handwriting")
        page.locator("#boardTextSize").fill("24"); page.locator("#boardTextSize").press("Tab")
        expect(page.locator("#saveStatus")).to_have_text("已自动保存到服务器")
        page.reload(wait_until="networkidle")
        expect(page.locator("[data-column-label]").first).to_have_css("font-size", "16px")
        expect(page.locator(".cell-text")).to_have_css("font-size", "24px")
        expect(page.locator(".cell-text")).to_have_css("text-align", "center")
        assert "Canvas Handwriting" in page.locator(".cell-text").evaluate("e => getComputedStyle(e).fontFamily")
        saved = store.read(board["id"])
        calls = page.evaluate("""async board => {
          const {composeBoardImage} = await import('/static/canvas-board-export.js?v=typography-contract');
          const context = (globalThis.OffscreenCanvasRenderingContext2D || CanvasRenderingContext2D).prototype;
          const original = context.fillText, calls = [];
          context.fillText = function(text,x,y,...args) {
            calls.push({text,x,y,font:this.font,align:this.textAlign});
            return original.call(this,text,x,y,...args);
          };
          try { await composeBoardImage(board,{includeText:true,imageHeight:200,aspectRatio:1,gap:6}); }
          finally { context.fillText = original; }
          return calls;
        }""", saved)
        by_text = {call["text"]: call for call in calls}
        assert by_text["MODEL"]["x"] == pytest.approx(106)
        assert "13px" in by_text["MODEL"]["font"]
        assert by_text["ROW"]["align"] == by_text["CAPTION"]["align"] == by_text["BODY"]["align"] == "center"
        assert by_text["ROW"]["x"] == pytest.approx(209)
        assert by_text["SHORT"]["x"] == pytest.approx(106)
        assert by_text["CAPTION"]["x"] == pytest.approx(106)
        assert "Canvas Serif" in by_text["CAPTION"]["font"]
        assert "Canvas Handwriting" in by_text["BODY"]["font"]
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()
