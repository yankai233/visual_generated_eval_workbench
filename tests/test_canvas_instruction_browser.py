import os
import re

import httpx
import pytest


pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires running workbench and Playwright")


def test_canvas_instruction_scope_previews_and_selection():
    playwright = pytest.importorskip("playwright.sync_api")
    url = os.environ["WORKBENCH_BROWSER_URL"]
    bootstrap = httpx.get(url + "/api/bootstrap", timeout=60).json()
    benchmark = next(b for b in bootstrap["benchmarks"] if b["name"] == "canvas_instruction_edit")
    assert benchmark["sample_count"] == 427 and "error" not in benchmark
    bootstrap.update(pipelines=[next(p for p in bootstrap["pipelines"] if p["name"] == "demo")],
                     gpus=[], jobs=[], benchmarks=[benchmark])
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1366, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        page.goto(url, wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        workspace.locator('[data-mode="benchmark"]').click()
        workspace.locator('[data-benchmark-filter="0"]').click()
        picker = page.locator("benchmark-samples-page")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("427 个样本")
        search = picker.locator("#sampleSearch")
        reference = picker.locator("#sampleReferenceFilter")
        reference.select_option("with")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("27 个样本")
        playwright.expect(picker.locator("#samplePageLabel")).to_have_text("1 / 1")
        search.fill("vibeedit-chair")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("1 个样本")
        search.fill("")
        reference.select_option("without")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("400 个样本")
        search.fill("Addition")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("100 个样本")
        picker.locator("#sampleTaskFilter").select_option("T2I")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("0 个样本")
        picker.locator("#sampleTaskFilter").select_option("")
        reference.select_option("")
        search.fill("vibeedit")
        playwright.expect(picker.locator(".sample-item")).to_have_count(27)
        picker.locator('[data-sample-id="vibeedit-chair"]').uncheck()
        picker.locator('[data-sample-preview="vibeedit-chair"][data-image-index="1"]').click()
        viewer = page.locator("benchmark-samples-page #benchmarkImageDialog")
        playwright.expect(viewer).to_be_visible()
        playwright.expect(viewer.locator("#benchmarkImageTitle")).to_contain_text("展示参考，非 GT")
        playwright.expect(viewer.locator("#benchmarkPreviewImage")).to_have_attribute("src", re.compile(r"/output.webp$"))
        playwright.expect(viewer.locator("#benchmarkPreviewImage")).to_be_visible()
        page.screenshot(path="logs/canvas-instruction-20261112/vibeedit-reference.png")
        viewer.locator("#closeBenchmarkImageBtn").click()
        playwright.expect(picker.locator('[data-sample-id="vibeedit-chair"]')).not_to_be_checked()
        for task in ["Addition", "Removal", "Replacement", "Translation"]:
            search.fill(task)
            playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("100 个样本")
        picker.locator('[data-sample-preview="vibebench-Translation_0001"][data-image-index="0"]').click()
        playwright.expect(viewer.locator("#benchmarkImageTitle")).to_contain_text("视觉指令（模型输入）")
        playwright.expect(viewer.locator("#benchmarkPreviewImage")).to_be_visible()
        viewer.locator("#benchmarkNextImage").click()
        playwright.expect(viewer.locator("#benchmarkImageTitle")).to_contain_text("干净原图（仅供查看）")
        page.set_viewport_size({"width": 390, "height": 844})
        playwright.expect(viewer.locator("#benchmarkPreviewImage")).to_be_visible()
        assert viewer.evaluate("e => e.scrollWidth <= e.clientWidth")
        page.screenshot(path="logs/canvas-instruction-20261112/mobile-source.png")
        viewer.locator("#closeBenchmarkImageBtn").click()
        search.fill("Level 2")
        playwright.expect(picker.locator("#sampleFilterCount")).to_have_text("0 个样本")
        search.fill("")
        picker.locator("#clearBenchmarkSamplesBtn").click()
        reference.select_option("with")
        picker.locator("#allBenchmarkSamplesBtn").click()
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 27 / 427")
        page.screenshot(path="logs/canvas-instruction-20261112/reference-filter-mobile.png")
        picker.locator("#applyBenchmarkSamplesBtn").click()
        playwright.expect(workspace.locator("#sampleTotal")).to_have_text("27")
        workspace.locator('[data-benchmark-filter="0"]').click()
        playwright.expect(reference).to_have_value("")
        playwright.expect(picker.locator("#sampleCount")).to_have_text("已选 27 / 427")
        assert not errors, errors
        browser.close()
