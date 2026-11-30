import json
import os

import pytest


pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires a running workbench")


def test_result_comparison_evaluation_dialog() -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    url = os.environ["WORKBENCH_BROWSER_URL"]

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def supply_other_task(route):
            response = route.fetch()
            data = response.json()
            data["tasks"].append({
                "id": "benchmark:demo",
                "label": "Demo",
                "benchmarks": [{"id": "demo", "label": "第一版"}, {"id": "demo-v2", "label": "第二版"}],
            })
            route.fulfill(response=response, json=data)

        def supply_comparison_sources(route):
            response = route.fetch()
            data = response.json()
            data["sources"] = [
                {"id": "benchmark:auto_relight_s", "label": "单图自动重打光", "sample_count": 50,
                 "methods": [], "task_types": ["TI2I"], "subsets": []},
                {"id": "benchmark:canvas_instruction_edit", "label": "Canvas 指令编辑", "sample_count": 1,
                 "methods": [], "task_types": ["CanvasEdit"], "subsets": []},
            ]
            route.fulfill(response=response, json=data)

        def supply_other_results(route):
            if "benchmark%3Ademo" not in route.request.url:
                route.continue_()
                return
            is_v2 = "benchmark=demo-v2" in route.request.url
            route.fulfill(json={
                "metrics": [{"id": "psnr", "label": "PSNR ↑ (dB)", "digits": 2}],
                "run": "demo-run-v2" if is_v2 else "demo-run-v1",
                "rows": [{"pipeline": "demo", "sample_count": 1, "scores": {"psnr": 29.5 if is_v2 else 25.0}}],
            })

        page.route("**/api/comparison/catalog", supply_comparison_sources)
        page.route("**/api/comparison/evaluation/catalog", supply_other_task)
        page.route("**/api/comparison/evaluation/results?*", supply_other_results)
        page.goto(url + "/compare")
        source_button = page.locator("#sourcePickerButton")
        source_button.click()
        assert page.evaluate("""() => {
          const menu = document.querySelector("#sourcePickerMenu");
          const search = document.querySelector("#queryInput").getBoundingClientRect();
          const bounds = menu.getBoundingClientRect();
          const x = Math.max(search.left, bounds.left) + 16;
          const y = Math.max(search.top, bounds.top) + 12;
          return x < Math.min(search.right, bounds.right) && y < Math.min(search.bottom, bounds.bottom)
            && menu.contains(document.elementFromPoint(x, y));
        }""")
        page.locator('[data-source-id="task:auto-relight-comparison"]').click()
        playwright.expect(page.locator("#relightBenchmarkSelect")).to_have_value("benchmark:auto_relight_s")
        button = page.locator(".compare-header").get_by_role("button", name="评估指标", exact=True)
        assert button.locator("xpath=following-sibling::*").filter(visible=True).first.get_attribute("data-auxiliary-trigger") is not None
        button.click()
        dialog = page.get_by_role("dialog", name="评估指标")
        task = page.locator("#evaluationTaskSelect")
        version = page.locator("#evaluationBenchmarkSelect")
        playwright.expect(dialog).to_be_visible()
        playwright.expect(task).to_have_value("benchmark:auto_relight_s")
        playwright.expect(version).to_have_value("auto_relight_s")
        playwright.expect(page.locator("#evaluationTableHead th")).to_have_count(18)
        playwright.expect(page.locator("#evaluationTableBody tr")).to_have_count(5)
        playwright.expect(page.locator("#evaluationStatus")).to_be_hidden()
        playwright.expect(dialog).not_to_contain_text("评测批次")
        assert dialog.bounding_box()["width"] > 920
        assert "68.81%" in page.locator("#evaluationTableBody").inner_text()

        cells = page.locator("#evaluationTableBody tr")
        for column, placements in (
            (2, (("GPT Image 2", "best", "rgb(180, 35, 24)"),
                 ("Seedream 5.0 Pro", "second", "rgb(29, 78, 216)"),
                 ("Seedream 5.0 (Lite)", "worst", "rgb(20, 114, 60)"))),
            (7, (("Seedream 5.0 Pro", "best", "rgb(180, 35, 24)"),
                 ("Seedream 5.0 Flash", "second", "rgb(29, 78, 216)"),
                 ("Seedream 5.5", "worst", "rgb(20, 114, 60)"))),
        ):
            for method, rank, color in placements:
                cell = cells.filter(has_text=method).locator("td").nth(column)
                playwright.expect(cell).to_have_class(f"evaluation-score-{rank}")
                playwright.expect(cell).to_have_css("color", color)

        task.select_option("benchmark:demo")
        playwright.expect(version).to_have_value("demo")
        playwright.expect(page.locator("#evaluationTableHead th")).to_have_count(3)
        playwright.expect(page.locator("#evaluationTableBody")).to_contain_text("25.00")
        playwright.expect(page.locator("#evaluationTableBody [class^='evaluation-score-']")).to_have_count(0)
        version.select_option("demo-v2")
        playwright.expect(page.locator("#evaluationTableBody")).to_contain_text("29.50")
        playwright.expect(page.locator("#evaluationStatus")).to_be_hidden()
        page.keyboard.press("Escape")
        playwright.expect(dialog).not_to_be_visible()

        source_button.click()
        page.locator("#sourcePickerMenu summary", has_text="画布编辑").click()
        page.locator('[data-source-id="benchmark:canvas_instruction_edit"]').click()
        button.click()
        playwright.expect(task).to_have_value("benchmark:canvas_instruction_edit")
        playwright.expect(page.locator("#evaluationStatus")).to_contain_text("当前任务尚未配置")
        task.select_option("benchmark:auto_relight_s")
        playwright.expect(page.locator("#evaluationTableWrap")).to_be_visible()
        assert not errors, json.dumps(errors, ensure_ascii=False)
        browser.close()
