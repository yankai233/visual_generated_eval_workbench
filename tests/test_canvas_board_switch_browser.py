"""A failed save must not trap users on one board or discard their draft."""
import json
import os
from urllib.parse import urlsplit

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires workbench and Chromium")


@pytest.mark.parametrize("failure", ["conflict", "save_error"])
def test_switch_board_preserves_unsaved_draft_after_failed_save(failure):
    from playwright.sync_api import sync_playwright, expect

    first, second = "1" * 32, "2" * 32
    boards = {
        first: {"id": first, "revision": 2, "updated_at": "2026-11-20", "title": "IC-Light",
                "cell_width": 200, "rows": [{"id": "r1", "label": "原布局", "cells": []}]},
        second: {"id": second, "revision": 1, "updated_at": "2026-11-20", "title": "LiveLight",
                 "cell_width": 200, "rows": [{"id": "r2", "label": "LiveLight结果", "cells": []}]},
    }
    draft = {**boards[first], "revision": 1 if failure == "conflict" else 2,
             "title": "IC-Light 未保存的排版", "rows": [{"id": "draft-row", "label": "本地修改", "cells": []}]}
    writes = []

    def route_api(route):
        path = urlsplit(route.request.url).path
        if route.request.method in {"PUT", "POST"}:
            if route.request.method == "PUT": writes.append(route.request.post_data_json)
            route.fulfill(status=500, json={"detail": "模拟保存失败"})
        elif path == "/api/canvas/boards": route.fulfill(json={"boards": list(boards.values())})
        elif path.startswith("/api/canvas/boards/"): route.fulfill(json=boards[path.rsplit("/", 1)[1]])
        elif path == "/api/canvas/catalog": route.fulfill(json={"methods": [], "benchmarks": []})
        elif path == "/api/canvas/assets": route.fulfill(json={"assets": [], "total": 0, "page": 1, "pages": 1})
        else: raise AssertionError(path)

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.add_init_script(f"localStorage.setItem({json.dumps('canvas-board-draft:' + first)}, {json.dumps(json.dumps(draft))});")
        page.route("**/api/canvas/**", route_api)
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/canvas#" + first, wait_until="networkidle")
        expect(page.locator("#boardTitle")).to_have_value(draft["title"])
        page.locator("#boardSelect").select_option(second)
        expect(page.locator("#boardTitle")).to_have_value("LiveLight")
        assert page.url.endswith("#" + second)
        stored = json.loads(page.evaluate("key => localStorage.getItem(key)", "canvas-board-draft:" + first))
        assert stored["rows"] == draft["rows"] and stored["title"] == draft["title"]
        page.locator("#boardSelect").select_option(first)
        expect(page.locator("#boardTitle")).to_have_value(draft["title"])
        expect(page.get_by_role("textbox", name="第 1 行说明")).to_have_value("本地修改")
        # Neither board was overwritten by the simulated save failure.
        assert boards[first]["title"] == "IC-Light" and boards[second]["title"] == "LiveLight"
        assert not writes if failure == "conflict" else writes
        browser.close()
