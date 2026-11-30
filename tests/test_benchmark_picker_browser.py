from __future__ import annotations

import json
import os
import re
from urllib.parse import parse_qs, urlparse

import pytest


pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires running workbench and Playwright")


def test_version_folders_expand_and_keep_state_through_selection() -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    bootstrap = {
        "pipelines": [], "gpus": [], "cuda": {"available": False}, "jobs": [],
        "benchmarks": [
            {"name": "t2i", "sample_count": 1, "task_types": ["T2I"]},
            {"name": "lighting_edit_v1", "sample_count": 1, "task_types": ["TI2I"]},
            {"name": "lighting_edit_v2", "sample_count": 1, "task_types": ["TI2I"]},
            {"name": "auto_relight_s", "sample_count": 1, "task_types": ["TI2I"], "deletable": True},
        ],
    }

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        page.route("**/api/benchmarks/*/samples?*", lambda route: route.fulfill(json={
            "samples": [{"id": "one", "task_type": "TI2I", "prompt": "sample", "input_images": []}],
        }))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"])
        workspace = page.locator("pipeline-workspace").first
        workspace.locator('[data-mode="benchmark"]').click()
        task = workspace.locator(".benchmark-folder > summary").filter(has_text="单图编辑")
        family = workspace.locator(".benchmark-folder > summary").filter(has_text="lighting_edit")
        version = workspace.locator('[data-benchmark-name="lighting_edit_v2"]')

        playwright.expect(task).to_have_css("display", "grid")
        playwright.expect(task).to_have_css("list-style-type", "none")
        playwright.expect(task.locator(".benchmark-folder-icon")).to_have_css("width", "14px")
        playwright.expect(family).to_be_hidden()
        task.focus()
        task.press("Enter")
        playwright.expect(family).to_be_visible()
        playwright.expect(version).to_be_hidden()
        family.click()
        version.get_by_role("checkbox").check()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("2")
        playwright.expect(family).to_contain_text("已选 1 / 2")
        playwright.expect(version).to_be_visible()
        task.click()
        playwright.expect(version).to_be_hidden()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("2")
        task.click()
        version.get_by_role("combobox").select_option("en")
        version.get_by_role("button", name="筛选样本").click()
        picker = page.locator("benchmark-samples-page")
        playwright.expect(picker.locator(".sample-item")).to_have_count(1)
        picker.get_by_role("button", name="返回工作台").click()
        playwright.expect(version.get_by_role("checkbox")).to_be_checked()
        playwright.expect(version.get_by_role("combobox")).to_have_value("en")
        browser.close()


def test_multiple_benchmarks_filter_cancel_pagination_restore_and_independence() -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    posts = []
    requests = []
    bootstrap = {
        "pipelines": [{"name": "demo", "display_name": "Demo", "group": "Test", "supported_tasks": ["T2I", "TI2I", "MultiReference"], "supported_devices": ["cpu"], "max_reference_images": None, "configs": ["default"], "config_statuses": {"default": {"available": True, "issues": []}}}],
        "gpus": [], "cuda": {"available": False}, "jobs": [],
        "benchmarks": [{"name": "first", "sample_count": 61}, {"name": "second", "sample_count": 2}],
    }

    def samples(route):
        parsed = urlparse(route.request.url)
        name = parsed.path.split("/")[-2]
        language = parse_qs(parsed.query)["language"][0]
        requests.append((name, language))
        rows = [{"id": str(index), "task_type": "T2I" if name == "first" else "TI2I", "prompt": f"{language} {name} sample {index}", "input_images": [] if name == "first" else ["ref.png"], "input_image_urls": []} for index in range(1, 62 if name == "first" else 3)]
        route.fulfill(json={"samples": rows})

    def submit(route):
        posts.append(route.request.post_data_json)
        route.fulfill(status=201, json={"id": "multi-ui", "status": "running", "progress": 0, "completed": 0, "total": 61, "message": "running", "results": [], "errors": [], "active": {}})

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.EventSource = class { constructor(url) { this.url = url; } close() {} };")
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        page.route("**/api/benchmarks/*/samples?*", samples)
        page.route("**/api/jobs", submit)
        page.goto(os.environ["WORKBENCH_BROWSER_URL"], wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        workspace.locator('[data-mode="benchmark"]').click()
        playwright.expect(workspace.locator(".benchmark-item")).to_have_count(2)
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("61")
        workspace.locator('[data-benchmark-check="1"]').check()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("63")
        workspace.locator('[data-benchmark-filter="0"]').click()
        dialog = page.locator("benchmark-samples-page")
        playwright.expect(dialog).to_be_visible()
        playwright.expect(page).to_have_url(re.compile(r"#benchmark-samples\?"))
        playwright.expect(workspace).not_to_be_visible()
        assert dialog.locator("#benchmarkSamplesPage").evaluate("e => e.tagName") == "MAIN"
        playwright.expect(dialog.locator(".sample-item")).to_have_count(50)
        dialog.locator("#nextSamplesBtn").click()
        playwright.expect(dialog.locator(".sample-item")).to_have_count(11)
        dialog.locator("#sampleSearch").fill("sample 61")
        playwright.expect(dialog.locator(".sample-item")).to_have_count(1)
        panel = dialog.get_by_role("complementary", name="筛选条件")
        toggle = dialog.locator("#toggleSampleFilters")
        sample_list = dialog.locator("#sampleList")
        playwright.expect(panel).to_be_visible()
        original_width = sample_list.bounding_box()["width"]
        toggle.click()
        playwright.expect(toggle).to_have_attribute("aria-expanded", "false")
        playwright.expect(panel).to_be_hidden()
        assert sample_list.bounding_box()["width"] > original_width
        playwright.expect(dialog.locator(".sample-item")).to_have_count(1)
        page.keyboard.press("Control+b")
        playwright.expect(toggle).to_have_attribute("aria-expanded", "true")
        playwright.expect(dialog.locator("#sampleSearch")).to_have_value("sample 61")
        dialog.locator("#clearBenchmarkSamplesBtn").click()
        # Browser back cancels the draft; forward and reload restore the page draft.
        page.go_back()
        playwright.expect(dialog).to_have_count(0)
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("63")
        page.go_forward()
        playwright.expect(dialog.locator("#sampleSearch")).to_have_value("sample 61")
        playwright.expect(dialog.locator('[data-sample-id="61"]')).not_to_be_checked()
        page.reload(wait_until="networkidle")
        playwright.expect(dialog.locator("#sampleSearch")).to_have_value("sample 61")
        playwright.expect(dialog.locator('[data-sample-id="61"]')).not_to_be_checked()
        dialog.locator("#applyBenchmarkSamplesBtn").click()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("62")
        workspace.locator('[data-benchmark-filter="1"]').click()
        playwright.expect(dialog.locator(".sample-item")).to_have_count(2)
        dialog.locator("#clearBenchmarkSamplesBtn").click()
        dialog.locator("#sampleTaskFilter").select_option("TI2I")
        dialog.locator("#sampleSearch").fill("sample 1")
        dialog.locator("#allBenchmarkSamplesBtn").click()
        dialog.locator("#applyBenchmarkSamplesBtn").click()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("61")
        workspace.locator('[data-benchmark-language="1"]').select_option("en")
        playwright.expect(workspace.locator("#runBtn")).to_be_enabled()
        assert ("second", "en") in requests
        workspace.locator('[data-benchmark-filter="0"]').click()
        playwright.expect(dialog.locator(".sample-item")).to_have_count(50)
        dialog.locator("#clearBenchmarkSamplesBtn").click()
        dialog.get_by_role("button", name="取消").click()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("61")
        workspace.locator('[data-benchmark-check="0"]').uncheck()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("1")
        workspace.locator('[data-benchmark-check="0"]').check()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("61")
        page.reload(wait_until="networkidle")
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("61")
        playwright.expect(workspace.locator('[data-benchmark-language="1"]')).to_have_value("en")
        workspace.locator('[data-benchmark-filter="0"]').click()
        dialog.locator("#sampleSearch").fill("sample 61")
        playwright.expect(dialog.locator('[data-sample-id="61"]')).not_to_be_checked()
        dialog.get_by_role("button", name="取消").click()
        page.locator("#addModelBtn").click()
        second = page.locator("pipeline-workspace").nth(1)
        second.locator('[data-mode="benchmark"]').click()
        playwright.expect(second.locator("#sampleTotal")).to_have_text("61")
        playwright.expect(second.locator('[data-benchmark-check="1"]')).to_be_checked()
        playwright.expect(second.locator('[data-benchmark-language="1"]')).to_have_value("en")
        second.locator('[data-benchmark-check="1"]').uncheck()
        playwright.expect(second.locator("#sampleTotal")).to_have_text("60")
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("61")
        page.screenshot(path="logs/ui-benchmark-multiple.png", full_page=False)
        workspace.locator('[data-benchmark-filter="1"]').click()
        playwright.expect(dialog.locator(".sample-item")).to_have_count(2)
        page.screenshot(path="logs/ui-benchmark-filter.png", full_page=False)
        dialog.get_by_role("button", name="取消").click()
        workspace.locator("#runBtn").click()
        assert len(posts) == 1
        assert posts[0]["benchmarks"] == [
            {"name": "first", "language": "zh", "sample_ids": [str(index) for index in range(1, 61)]},
            {"name": "second", "language": "en", "sample_ids": ["1"]},
        ]
        playwright.expect(workspace.locator('[data-benchmark-filter="0"]')).to_be_disabled()
        playwright.expect(second.locator('[data-benchmark-filter="0"]')).to_be_enabled()
        assert not errors
        # Legacy browser sessions are migrated without losing their subset/language.
        legacy_page = browser.new_page()
        legacy_page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        legacy_page.route("**/api/benchmarks/*/samples?*", samples)
        legacy_page.add_init_script("sessionStorage.setItem('visual-gen-eval-workspaces-v1', " + json.dumps(json.dumps([{"id": "legacy", "number": 1, "mode": "benchmark", "benchmark": "first", "language": "en", "selectedSamples": ["1"]}])) + ");")
        legacy_page.goto(os.environ["WORKBENCH_BROWSER_URL"], wait_until="networkidle")
        legacy = legacy_page.locator("pipeline-workspace").first
        playwright.expect(legacy.locator("#sampleTotal")).to_have_text("1")
        playwright.expect(legacy.locator('[data-benchmark-language="0"]')).to_have_value("en")
        browser.close()
