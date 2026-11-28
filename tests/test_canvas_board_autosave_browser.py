"""Verify a real edit reaches the server after a transient failure, without Save."""
import json
import os
from urllib.parse import urlsplit

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires workbench and Chromium")


def test_automatic_save_retries_and_survives_reload_without_manual_save():
    from playwright.sync_api import sync_playwright, expect

    board_id = "3" * 32
    board = {"id": board_id, "revision": 1, "updated_at": "2026-11-20", "title": "自动保存测试",
             "cell_width": 200, "rows": [{"id": "r1", "label": "原说明", "cells": []}]}
    requests = []
    def route_api(route):
        path = urlsplit(route.request.url).path
        if route.request.method == "PUT":
            payload = route.request.post_data_json
            requests.append(payload)
            if len(requests) == 1:
                route.fulfill(status=503, json={"detail": "暂时断网"})
            else:
                assert payload["revision"] == board["revision"]
                board.update(payload, revision=board["revision"] + 1)
                route.fulfill(json=board)
        elif path == "/api/canvas/boards": route.fulfill(json={"boards": [board]})
        elif path.startswith("/api/canvas/boards/"): route.fulfill(json=board)
        elif path == "/api/canvas/catalog": route.fulfill(json={"methods": [], "benchmarks": []})
        elif path == "/api/canvas/assets": route.fulfill(json={"assets": [], "total": 0, "page": 1, "pages": 1})
        else: raise AssertionError(path)

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.route("**/api/canvas/**", route_api)
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + board_id, wait_until="networkidle")
        status = page.locator("#saveStatus")
        expect(status).to_have_attribute("data-save-state", "saved")
        expect(status).to_have_css("background-color", "rgb(37, 132, 88)")
        page.get_by_role("textbox", name="第 1 行说明").fill("不点击保存也写入服务器")
        expect(status).to_have_attribute("data-save-state", "pending")
        expect(status).to_have_css("background-color", "rgb(212, 161, 30)")
        expect(status).to_have_text("自动保存失败 · 草稿已保留，正在重试…")
        assert json.loads(page.evaluate("key => localStorage.getItem(key)", "canvas-board-draft:" + board_id))["rows"][0]["label"] == "不点击保存也写入服务器"
        expect(status).to_have_attribute("data-save-state", "saved", timeout=8000)
        assert len(requests) == 2 and board["rows"][0]["label"] == "不点击保存也写入服务器"
        page.reload(wait_until="networkidle")
        expect(page.get_by_role("textbox", name="第 1 行说明")).to_have_value("不点击保存也写入服务器")
        assert page.evaluate("key => localStorage.getItem(key)", "canvas-board-draft:" + board_id) is None
        browser.close()
