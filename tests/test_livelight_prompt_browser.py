"""Blank descriptive text must not block numeric-light image relighting."""
import os

import pytest


pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"),
                               reason="requires running workbench and Playwright")


def test_optional_prompt_can_submit_on_gpu0_without_weakening_text_models():
    from playwright.sync_api import sync_playwright, expect
    from src.utils.paths import BENCHMARK_ROOT

    base = {"group": "Relighting", "supported_tasks": ["Relighting"],
            "supported_devices": ["cuda"], "max_reference_images": 1,
            "default_num_inference_steps": 4, "configs": ["default"],
            "config_statuses": {"default": {"available": True, "issues": []}}}
    bootstrap = {"pipelines": [
        {**base, "name": "livelight", "display_name": "LiveLight", "requires_prompt": False, "supported_tasks": ["LightGuidedRelighting"]},
        {**base, "name": "text_relight", "display_name": "Text-conditioned model"},
    ], "gpus": [{"id": "0", "name": "Test GPU", "memory_free_mb": 8000}],
       "cuda": {"available": True}, "jobs": [], "benchmarks": []}
    posts = []

    def submit(route):
        posts.append(route.request.post_data_json)
        route.fulfill(status=201, json={"id": "prompt-regression", "status": "completed",
            "total": 1, "completed": 1, "succeeded": 1, "failed": 0,
            "progress": 1, "results": [], "errors": [], "active": {}, "message": "Done"})

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1500, "height": 1000})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.route("**/api/bootstrap", lambda route: route.fulfill(json=bootstrap))
        page.route("**/api/uploads", lambda route: route.fulfill(json={"path": ".uploads/mock/toy.png"}))
        page.route("**/api/jobs", submit)
        page.add_init_script("window.EventSource=class {close(){}};")
        page.goto(os.environ["WORKBENCH_BROWSER_URL"], wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        workspace.locator("[data-mode=custom]").click()
        expect(workspace.locator("#taskType")).to_have_value("LightGuidedRelighting")
        workspace.locator("#imageInput").set_input_files(
            str(BENCHMARK_ROOT / "relighting_direction_v1/images/toy.png"))
        expect(workspace.locator("#referenceCount")).to_have_text("已上传 1/1 张参考图")
        expect(workspace.locator("#promptInput")).to_have_value("")
        expect(workspace.locator("#runBtn")).to_be_enabled()
        expect(workspace.locator('label[for="promptInput"]')).to_have_text("说明（可选）")
        workspace.locator("[data-action=pipeline]").select_option("text_relight")
        expect(workspace.locator("#runBtn")).to_be_disabled()
        expect(workspace.locator("#runBtn")).to_have_attribute("title", "请输入 Prompt")
        workspace.locator("[data-action=pipeline]").select_option("livelight")
        expect(workspace.locator("#runBtn")).to_be_enabled()
        workspace.locator("#runBtn").click()
        expect(workspace.locator("#runBtn")).to_be_enabled()
        assert len(posts) == 1
        assert posts[0]["pipelines"][0]["gpu_ids"] == ["0"]
        assert posts[0]["custom_samples"][0]["prompt"] == ""
        assert posts[0]["custom_samples"][0]["task_type"] == "LightGuidedRelighting"
        assert not errors
        browser.close()
