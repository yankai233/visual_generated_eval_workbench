"""Exercise real benchmark data and selection payloads without launching GPU jobs."""
import json
import os
from pathlib import Path

import httpx
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires workbench and Chromium")


def test_iclight_group_subsets_selection_restore_and_legacy_session():
    playwright = pytest.importorskip("playwright.sync_api")
    url = os.environ["WORKBENCH_BROWSER_URL"]
    bootstrap = httpx.get(url + "/api/bootstrap", timeout=60, trust_env=False).json()
    bootstrap["pipelines"] = [p for p in bootstrap["pipelines"] if p["name"] == "ic_light_fc"]
    bootstrap["benchmarks"] = [b for b in bootstrap["benchmarks"] if b["name"].startswith("ic_light_")]
    assert len(bootstrap["benchmarks"]) == 6
    bootstrap["jobs"] = []
    bootstrap["gpus"] = [{"id": "1", "name": "test GPU", "memory_free_mb": 8000}]
    counts = {b["name"]: b["sample_count"] for b in bootstrap["benchmarks"] if b["name"] in ("ic_light_official_fc", "ic_light_real_mit", "ic_light_real_wildrelight")}
    errors, posts = [], []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1050})
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))

        def submit(route):
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": "mock-group", "status": "completed", "total": 54,
                          "completed": 54, "progress": 1, "results": [], "errors": [], "active": {}})

        page.route("**/api/jobs", submit)
        page.goto(url, wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        workspace.locator('[data-mode="benchmark"]').click()
        playwright.expect(workspace.locator(".benchmark-item")).to_have_count(2)
        playwright.expect(workspace.locator(".benchmark-item strong")).to_have_text(["ic-bench-单图", "ic-light-背景重打光"])
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("70")
        workspace.locator('[data-benchmark-filter="0"]').click()
        picker = page.locator("benchmark-samples-page")
        playwright.expect(picker.locator("#sampleGroupFilter")).not_to_be_visible()
        subset = picker.locator("#sampleSubsetFilter")
        playwright.expect(subset.locator("option")).to_have_count(4)
        for name, count in counts.items():
            subset.select_option(name)
            playwright.expect(picker.locator("#sampleFilterCount")).to_have_text(f"{count} 个样本")
            playwright.expect(picker.locator(".sample-item")).to_have_count(count)
        subset.select_option("ic_light_real_mit")
        picker.locator("#sampleTaskFilter").select_option("BackgroundRelighting")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("0 个样本")
        picker.locator("#sampleTaskFilter").select_option("")
        picker.locator("#onlyFilteredSamplesBtn").click()
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 36 / 70")
        # History reload preserves both the subset filter and unapplied selection.
        page.reload(wait_until="networkidle")
        playwright.expect(subset).to_have_value("ic_light_real_mit")
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 36 / 70")
        subset.select_option("ic_light_real_wildrelight")
        picker.locator("#allBenchmarkSamplesBtn").click()
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 54 / 70")
        output = Path("output/relighting-integration")
        output.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(output / "platform-iclight-subsets.png"))
        page.set_viewport_size({"width": 390, "height": 844})
        assert picker.locator("#benchmarkSamplesPage").evaluate("e => e.scrollWidth <= e.clientWidth")
        page.set_viewport_size({"width": 1550, "height": 1050})
        picker.locator("#applyBenchmarkSamplesBtn").click()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("54")
        page.reload(wait_until="networkidle")
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("54")
        # Reloading prompts must preserve IDs even while samples are temporarily cleared.
        workspace.locator('[data-benchmark-language="0"]').select_option("en")
        playwright.expect(workspace.locator("#runBtn")).to_be_enabled()
        page.reload(wait_until="networkidle")
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("54")
        workspace.locator("#runBtn").click()
        assert len(posts) == 1
        rows = posts[0]["benchmarks"]
        assert [(r["name"], r["language"], len(r["sample_ids"])) for r in rows] == [
            ("ic_light_real_mit", "en", 36), ("ic_light_real_wildrelight", "en", 18)]
        assert all("::" not in sample_id for row in rows for sample_id in row["sample_ids"])
        # Existing sessions with a selected subset migrate without selecting other datasets.
        legacy = browser.new_page()
        legacy.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        saved = [{"id": "legacy-iclight", "number": 1, "mode": "benchmark", "benchmarks": [
            {"name": "ic_light_official_fc", "enabled": True, "language": "en", "sample_ids": ["fc-01"]}]}]
        legacy.add_init_script("sessionStorage.setItem('visual-gen-eval-workspaces-v1', " + json.dumps(json.dumps(saved)) + ");")
        legacy.goto(url, wait_until="networkidle")
        migrated = legacy.locator("pipeline-workspace").first
        playwright.expect(migrated.locator("#sampleTotal")).to_have_text("1")
        playwright.expect(migrated.locator('[data-benchmark-language="0"]')).to_have_value("en")
        migrated.locator('[data-benchmark-filter="0"]').click()
        playwright.expect(legacy.locator('[data-sample-id="ic_light_official_fc::fc-01"]')).to_be_checked()
        assert not errors, errors
        browser.close()


def test_relight_parent_groups_numeric_benchmarks_and_iclight():
    playwright = pytest.importorskip("playwright.sync_api")
    url = os.environ["WORKBENCH_BROWSER_URL"]
    bootstrap = httpx.get(url + "/api/bootstrap", timeout=60, trust_env=False).json()
    bootstrap["pipelines"] = [p for p in bootstrap["pipelines"] if p["name"] == "livelight"]
    bootstrap["benchmarks"] = [b for b in bootstrap["benchmarks"] if b["name"].startswith(("ic_light_", "relighting_"))]
    assert len(bootstrap["benchmarks"]) == 9
    bootstrap["jobs"] = []
    bootstrap["gpus"] = [{"id": "0", "name": "test GPU", "memory_free_mb": 8000}]
    posts, errors = [], []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1050})
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        page.on("pageerror", lambda error: errors.append(str(error)))

        def submit(route):
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": "mock-relight-group", "status": "completed", "total": 42,
                          "completed": 42, "progress": 1, "results": [], "errors": [], "active": {}})

        page.route("**/api/jobs", submit)
        page.goto(url, wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        workspace.locator('[data-mode="benchmark"]').click()
        playwright.expect(workspace.locator(".benchmark-item")).to_have_count(2)
        playwright.expect(workspace.locator(".benchmark-item strong")).to_have_text(["ic-bench-单图", "ic-light-背景重打光"])
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("130")
        workspace.locator('[data-benchmark-filter="0"]').click()
        picker = page.locator("benchmark-samples-page")
        group = picker.locator("#sampleGroupFilter")
        child = picker.locator("#sampleSubsetFilter")
        playwright.expect(group.locator("option")).to_have_count(5)
        playwright.expect(child).not_to_be_visible()
        group.select_option("ic_light")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("70 个样本")
        playwright.expect(child.locator("option")).to_have_count(4)
        child.select_option("ic_light_real_mit")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("36 个样本")
        # Switching parent clears the previous child filter instead of producing zero rows.
        for name, count in [("direction", 24), ("color", 18), ("intensity", 18)]:
            group.select_option(f"relighting_{name}_v1")
            playwright.expect(picker.locator("#sampleFilterCount")).to_have_text(f"{count} 个样本")
            playwright.expect(child).not_to_be_visible()
        group.select_option("relighting_direction_v1")
        picker.locator("#onlyFilteredSamplesBtn").click()
        group.select_option("relighting_color_v1")
        picker.locator("#allBenchmarkSamplesBtn").click()
        page.reload(wait_until="networkidle")
        playwright.expect(group).to_have_value("relighting_color_v1")
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 42 / 130")
        group.select_option("ic_light")
        child.select_option("ic_light_real_mit")
        page.reload(wait_until="networkidle")
        playwright.expect(group).to_have_value("ic_light")
        playwright.expect(child).to_have_value("ic_light_real_mit")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("36 个样本")
        page.screenshot(path="output/relighting-integration/platform-relight-hierarchy.png")
        page.set_viewport_size({"width": 390, "height": 844})
        assert picker.locator("#benchmarkSamplesPage").evaluate("e => e.scrollWidth <= e.clientWidth")
        picker.locator("#applyBenchmarkSamplesBtn").click()
        page.set_viewport_size({"width": 1550, "height": 1050})
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("42")
        page.reload(wait_until="networkidle")
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("42")
        workspace.locator("#runBtn").click()
        assert len(posts) == 1
        assert [(row["name"], len(row["sample_ids"])) for row in posts[0]["benchmarks"]] == [
            ("relighting_direction_v1", 24), ("relighting_color_v1", 18)]
        assert all("::" not in sid for row in posts[0]["benchmarks"] for sid in row["sample_ids"])
        assert not errors, errors
        browser.close()


def test_background_benchmark_is_a_peer_and_submits_original_datasets():
    playwright = pytest.importorskip("playwright.sync_api")
    url = os.environ["WORKBENCH_BROWSER_URL"]
    bootstrap = httpx.get(url + "/api/bootstrap", timeout=60, trust_env=False).json()
    bootstrap["pipelines"] = [p for p in bootstrap["pipelines"] if p["name"] == "ic_light_fbc"]
    bootstrap["benchmarks"] = [b for b in bootstrap["benchmarks"] if b["name"].startswith(("ic_light_", "relighting_"))]
    bootstrap["jobs"] = []
    bootstrap["gpus"] = [{"id": "0", "name": "test GPU", "memory_free_mb": 8000}]
    posts = []
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1050})
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))

        def submit(route):
            posts.append(route.request.post_data_json)
            route.fulfill(status=201, json={"id": "mock-background", "status": "completed", "total": 29,
                          "completed": 29, "progress": 1, "results": [], "errors": [], "active": {}})

        page.route("**/api/jobs", submit)
        page.goto(url, wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        workspace.locator('[data-mode="benchmark"]').click()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("130")
        workspace.locator('[data-benchmark-check="0"]').uncheck()
        workspace.locator('[data-benchmark-check="1"]').check()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("29")
        workspace.locator('[data-benchmark-filter="1"]').click()
        picker = page.locator("benchmark-samples-page")
        group, child = picker.locator("#sampleGroupFilter"), picker.locator("#sampleSubsetFilter")
        playwright.expect(group).not_to_be_visible()
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("29 个样本")
        playwright.expect(child.locator("option")).to_have_count(4)
        picker.locator("#onlyFilteredSamplesBtn").click()
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 29 / 29")
        child.select_option("ic_light_official_fbc")
        picker.locator("#allBenchmarkSamplesBtn").click()
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 29 / 29")
        child.select_option("")
        page.reload(wait_until="networkidle")
        playwright.expect(picker.locator("#benchmarkDialogTitle")).to_have_text("ic-light-背景重打光")
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 29 / 29")
        page.screenshot(path="output/relighting-integration/platform-background-benchmark.png")
        picker.locator("#applyBenchmarkSamplesBtn").click()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("29")
        workspace.locator("#runBtn").click()
        assert len(posts) == 1
        assert [(row["name"], len(row["sample_ids"])) for row in posts[0]["benchmarks"]] == [
            ("ic_light_official_fbc", 5), ("ic_light_real_backgrounds", 12), ("ic_light_real_portraits_fbc", 12)]
        browser.close()
