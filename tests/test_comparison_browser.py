from __future__ import annotations

import io
import os
from urllib.parse import parse_qs, urlparse

import pytest
from PIL import Image

from src.data.result_catalog import ResultCatalog
from src.data.schemas import SampleModel
from src.tools.canvas_store import CanvasLayout, CanvasStore
from test_comparison import add_result


pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires running workbench and Playwright")


def choose_source(page, source_id: str) -> None:
    page.locator("#sourcePickerButton").click()
    choice = page.locator(f'[data-source-id="{source_id}"]')
    for summary in choice.locator("xpath=ancestor::details/summary").all():
        if summary.locator("..").get_attribute("open") is None:
            summary.click()
    choice.click()


def test_auto_relighting_has_one_entry_with_benchmark_version_and_mode_filters(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    root = tmp_path / "gen"
    general = "benchmark:auto_relight_compare1"
    portrait = "benchmark:auto_relight_compare1_portraits"
    full = "benchmark:auto_relight_s"
    sample = SampleModel(id="one", prompt="优化光照")
    for index, (source, config) in enumerate([
        (general, "commercial_v4"), (portrait, "commercial_v4"), (portrait, "commercial_v4_vlm_once"),
        (full, "commercial_v2"), (full, "commercial_v9_vlm_once"),
    ]):
        add_result(root, "a", f"{index:02}", sample, source, config=config)
    catalog = ResultCatalog(root, tmp_path / "benchmarks")

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.route("**/api/folder-organizer/results", lambda route: route.fulfill(json={"entries": {}, "folders": {}}))
        page.route("**/api/comparison/catalog", lambda route: route.fulfill(json={**catalog.catalog(), "pipeline_labels": {}}))
        page.route("**/api/comparison/view", lambda route: route.fulfill(json=catalog.view(route.request.post_data_json)))
        page.route("**/api/comparison/thumbnail?*", lambda route: route.abort())
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/compare?source=" + general)
        page.locator("#sourcePickerButton").click()
        menu = page.locator("#sourcePickerMenu")
        playwright.expect(menu.locator("[data-source-id]")).to_have_count(1)
        playwright.expect(menu.get_by_role("button", name="单图自动重打光对比", exact=False)).to_be_visible()
        page.locator("#sourcePickerButton").click()
        benchmark = page.get_by_label("选择重打光 Benchmark")
        version = page.get_by_label("选择提示词版本")
        mode = page.get_by_label("选择重打光编辑方式")
        playwright.expect(benchmark.locator("option")).to_have_text(["通用对比 · 1", "人像对比 · 1", "完整 Benchmark · 1"])
        benchmark.select_option(portrait)
        version.select_option(label="V4")
        mode.select_option("vlm_planned")
        playwright.expect(page.locator(".comparison-table")).to_have_attribute("data-source", portrait)
        playwright.expect(page.locator(".editing-mode-tag")).to_have_text("VLM 规划式编辑")
        benchmark.select_option(full)
        playwright.expect(version.locator("option")).to_have_text(["全部版本", "V9", "V2"])
        version.select_option(label="V2")
        playwright.expect(mode.locator("option")).to_have_text(["全部编辑方式", "直接提示编辑"])
        playwright.expect(page.locator(".comparison-table")).to_have_attribute("data-source", full)
        playwright.expect(page.locator(".editing-mode-tag")).to_have_text("直接提示编辑")
        benchmark.select_option(portrait)
        playwright.expect(version).to_have_value("4")
        playwright.expect(mode).to_have_value("vlm_planned")
        browser.close()


def test_relight_task_subsets_and_cross_method_alignment(tmp_path):
    playwright = pytest.importorskip("playwright.sync_api")
    root = tmp_path / "gen"
    image = tmp_path / "ref.png"
    Image.new("RGB", (64, 64), "red").save(image)
    sample = SampleModel(id="same", task_type="Relighting", prompt="light", input_images=[str(image)])
    for method, dataset in [("ic_light_fc", "ic_light_official_fc"), ("livelight", "ic_light_official_fc"),
                            ("ic_light_fbc", "ic_light_official_fbc"), ("livelight", "relighting_direction_v1"), ("ic_light_fc", "ic_light_real_mit")]:
        add_result(root, method, "001", sample, f"benchmark:{dataset}")
    catalog = ResultCatalog(root, tmp_path / "benchmarks")

    def handle_api(route):
        parsed = urlparse(route.request.url)
        operation = parsed.path.rsplit("/", 1)[-1]
        query = parse_qs(parsed.query)
        if operation == "thumbnail":
            route.fulfill(body=image.read_bytes(), content_type="image/png")
            return
        if operation == "catalog":
            response = {**catalog.catalog(), "pipeline_labels": {}}
        elif operation == "view":
            response = catalog.view(route.request.post_data_json)
        elif operation == "samples":
            response = {"samples": catalog.samples(query["source"][0], query.get("subset_group", [""])[0], query.get("subset", [""])[0])}
        else:
            raise AssertionError(operation)
        route.fulfill(json=response)

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/api/comparison/**", handle_api)
        page.route("**/api/folder-organizer/results", lambda route: route.fulfill(json={"folders": {}, "entries": {}}))
        page.route("**/files/output/**", lambda route: route.fulfill(body=image.read_bytes(), content_type="image/png"))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"] + "/compare", wait_until="networkidle")
        playwright.expect(page.locator("#sourcePickerMenu [data-source-id]")).to_have_count(2)
        playwright.expect(page.locator("#sourcePickerButton")).to_contain_text("ic-bench-单图")
        playwright.expect(page.locator('[data-source-id="task:ic-bench-single"]')).to_have_attribute("aria-current", "true")
        playwright.expect(page.locator("#sourcePickerMenu details details > summary")).to_contain_text("IC-Light")
        playwright.expect(page.locator(".method-column")).to_have_count(2)
        playwright.expect(page.locator("#rowCount")).to_have_text("3 个样本")
        page.locator("#subsetGroupSelect").select_option("ic_light")
        playwright.expect(page.locator("#rowCount")).to_have_text("2 个样本")
        page.locator("#subsetSelect").select_option("benchmark:ic_light_official_fc")
        playwright.expect(page.locator("#rowCount")).to_have_text("1 个样本")
        playwright.expect(page.locator(".cell-image-button")).to_have_count(2)
        page.locator("#refreshBtn").click()
        playwright.expect(page.locator("#subsetSelect")).to_have_value("benchmark:ic_light_official_fc")
        page.locator("#samplesBtn").click()
        playwright.expect(page.locator("[data-sample-key]")).to_have_count(1)
        page.locator("#noSamplesBtn").click()
        page.locator("#applySamplesBtn").click()
        playwright.expect(page.locator("#rowCount")).to_have_text("0 个样本")
        page.locator("#subsetGroupSelect").select_option("relighting_direction_v1")
        playwright.expect(page.locator("#subsetField")).not_to_be_visible()
        playwright.expect(page.locator("#rowCount")).to_have_text("1 个样本")
        playwright.expect(page.locator(".sample-column")).to_contain_text("光照方向")
        page.locator("#subsetGroupSelect").select_option("")
        playwright.expect(page.locator("#rowCount")).to_have_text("3 个样本")
        choose_source(page, "task:ic-light-background")
        playwright.expect(page.locator("#rowCount")).to_have_text("1 个样本")
        playwright.expect(page.locator(".sample-column")).to_contain_text("官方样例 · 前景＋背景")
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert not errors, errors
        browser.close()


def test_comparison_matrix_filters_versions_and_manual_groups(tmp_path) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    root = tmp_path / "gen"
    sample = SampleModel(id="1", prompt="first case")
    add_result(root, "a", "20261019T100000", sample, "benchmark:test")
    add_result(root, "a", "20261019T110000", sample, "benchmark:test", image_count=2)
    add_result(root, "b", "20261019T100000", sample, "benchmark:test")
    add_result(root, "a", "20261019T100000", sample.model_copy(update={"id": "2", "prompt": "second case"}), "benchmark:test")
    add_result(root, "a", "20261019T120000", sample)
    add_result(root, "b", "20261019T120000", sample)
    add_result(root, "b", "20261019T130000", sample.model_copy(update={"id": "other", "prompt": "other input"}))
    catalog = ResultCatalog(root, tmp_path / "benchmarks")

    def handle_api(route):
        parsed = urlparse(route.request.url)
        operation = parsed.path.rsplit("/", 1)[-1]
        query = parse_qs(parsed.query)
        payload = route.request.post_data_json if route.request.method == "POST" else {}
        if operation == "thumbnail":
            route.fulfill(body=buffer.getvalue(), content_type="image/png")
            return
        if operation == "catalog":
            response = {**catalog.catalog(), "pipeline_labels": {"a": "Method A", "b": "Method B"}}
            response["timing_summary"].append({
                "source": "benchmark:other", "benchmark": "other", "pipeline": "a",
                "sample_count": 1, "average_generation_seconds": 4.0,
            })
        elif operation == "view":
            response = catalog.view(payload)
        elif operation == "samples":
            response = {"samples": catalog.samples(query["source"][0])}
        elif operation == "records":
            response = {"records": catalog.records(query["source"][0])}
        elif operation == "group":
            catalog.set_group(payload["result_ids"], payload["name"])
            response = {"ok": True}
        else:
            raise AssertionError(operation)
        route.fulfill(json=response)

    buffer = io.BytesIO()
    Image.new("RGB", (100, 80), "#80a08a").save(buffer, format="PNG")
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1550, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/api/comparison/**", handle_api)
        page.route("**/files/output/**", lambda route: route.fulfill(body=buffer.getvalue(), content_type="image/png"))
        page.route("**/api/display-translations", lambda route: route.fulfill(
            json={"translations": [None] * len(route.request.post_data_json["texts"])}
        ))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"].rstrip("/") + "/compare", wait_until="networkidle")
        playwright.expect(page.locator(".comparison-table thead th")).to_have_count(3)
        playwright.expect(page.locator(".comparison-table tbody tr")).to_have_count(2)
        playwright.expect(page.locator(".cell-missing")).to_have_count(1)
        playwright.expect(page.locator("[data-cell-version]")).to_have_count(1)
        playwright.expect(page.locator("[data-cell-image]")).to_have_count(1)
        page.locator(".cell-details").first.locator("summary").click()
        playwright.expect(page.locator(".cell-details").first).to_contain_text("生成耗时 2.50 秒")
        preview = page.locator(".cell-image-button img").first
        assert preview.bounding_box()["width"] <= 260
        assert preview.bounding_box()["height"] <= 260
        page.set_viewport_size({"width": 2200, "height": 1200})
        assert preview.bounding_box()["width"] <= 260  # no stretching on wide screens
        assert page.locator(".comparison-table").bounding_box()["width"] == 780
        page.locator("[data-remove-column]").last.click()
        playwright.expect(page.locator(".comparison-table thead th")).to_have_count(2)
        assert preview.bounding_box()["width"] <= 260  # one method stays compact too
        page.locator("#addMethodBtn").click()
        playwright.expect(page.locator(".comparison-table thead th")).to_have_count(3)
        page.set_viewport_size({"width": 1550, "height": 1000})
        page.locator("[data-cell-image]").select_option("1")
        page.locator(".cell-image-button").first.click()
        playwright.expect(page.locator("#imageDialog")).to_be_visible()
        page.locator("#closeImageBtn").click()
        page.locator("[data-cell-version]").select_option("1")
        playwright.expect(page.locator("[data-cell-image]")).to_have_count(0)
        page.locator("#onlyCommonInput").check()
        playwright.expect(page.locator(".comparison-table tbody tr")).to_have_count(1)
        page.locator("#onlyCommonInput").uncheck()
        page.get_by_role("button", name="移动列 Method B", exact=True).press("ArrowLeft")
        playwright.expect(page.locator(".comparison-table .column-title")).to_have_text(
            ["样本", "Method B", "Method A"]
        )
        playwright.expect(page.locator(".comparison-table tbody tr").first.locator("td").nth(1).locator("img")).to_have_attribute(
            "alt", "Method B · 1"
        )
        cards = page.locator(".method-column")
        dropdowns = cards.locator('[data-method-field="pipeline"]')
        assert dropdowns.evaluate_all("nodes => nodes.map(node => node.value)") == ["b", "a"]
        playwright.expect(cards.locator(".method-position span")).to_have_text(["方法 1", "方法 2"])
        cards.nth(1).get_by_role("combobox", name="配置", exact=True).select_option("default")
        cards.nth(1).get_by_role("combobox", name="生成批次").select_option("20261019T110000")
        playwright.expect(page.locator("#rowCount")).to_have_text("1 个样本")
        image_choice = page.locator("[data-cell-image]")
        image_choice.select_option("1")
        handle = page.get_by_role("button", name="移动方法 2", exact=True).bounding_box()
        target = cards.first.bounding_box()
        page.mouse.move(handle["x"] + handle["width"] / 2, handle["y"] + handle["height"] / 2)
        page.mouse.down()
        page.mouse.move(target["x"] + target["width"] / 2, target["y"] + 20, steps=8)
        page.mouse.up()
        assert dropdowns.evaluate_all("nodes => nodes.map(node => node.value)") == ["a", "b"]
        playwright.expect(cards.locator(".method-position span")).to_have_text(["方法 1", "方法 2"])
        playwright.expect(cards.first.get_by_role("combobox", name="配置", exact=True)).to_have_value("default")
        playwright.expect(cards.first.get_by_role("combobox", name="生成批次")).to_have_value("20261019T110000")
        playwright.expect(image_choice).to_have_value("1")
        playwright.expect(page.locator(".comparison-table .column-title")).to_have_text(["样本", "Method A · default", "Method B"])
        cards.first.get_by_role("combobox", name="配置", exact=True).select_option("")
        playwright.expect(page.locator(".comparison-table .column-title")).to_have_text(["样本", "Method A", "Method B"])
        page.get_by_role("button", name="移动列 Method B", exact=True).press("ArrowLeft")
        assert dropdowns.evaluate_all("nodes => nodes.map(node => node.value)") == ["b", "a"]
        page.reload(wait_until="networkidle")
        playwright.expect(page.locator(".comparison-table .column-title")).to_have_text(
            ["样本", "Method B", "Method A"]
        )
        page.locator("#samplesBtn").click()
        page.locator("#noSamplesBtn").click()
        page.locator("#applySamplesBtn").click()
        playwright.expect(page.locator("#rowCount")).to_have_text("0 个样本")
        page.locator("#samplesBtn").click()
        page.locator("#allSamplesBtn").click()
        page.locator("#applySamplesBtn").click()
        playwright.expect(page.locator(".comparison-table tbody tr")).to_have_count(2)
        page.screenshot(path="logs/ui-comparison-matrix.png", full_page=True)
        choose_source(page, "users")
        playwright.expect(page.locator(".comparison-table tbody tr")).to_have_count(2)
        page.locator("#groupsBtn").click()
        page.locator("#groupNameInput").fill("对比组")
        for choice in page.locator("[data-result-key]").all():
            choice.check()
        page.locator("#applyGroupsBtn").click()
        playwright.expect(page.locator(".comparison-table tbody tr")).to_have_count(1)
        playwright.expect(page.locator(".sample-column")).to_contain_text("对比组")
        playwright.expect(page.locator(".warning-tag")).to_contain_text("输入不同")
        page.reload(wait_until="networkidle")
        choose_source(page, "users")
        playwright.expect(page.locator(".comparison-table tbody tr")).to_have_count(1)
        page.locator("#groupsBtn").click()
        playwright.expect(page.locator("#groupsDialog")).to_be_visible()
        playwright.expect(page.locator("[data-result-key]")).to_have_count(3)
        for choice in page.locator("[data-result-key]").all():
            choice.check()
        page.locator("#resetGroupsBtn").click()
        playwright.expect(page.locator(".comparison-table tbody tr")).to_have_count(2)
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert preview.bounding_box()["width"] <= 220
        matrix = page.locator("#matrixViewport")
        assert matrix.evaluate("element => element.scrollWidth > element.clientWidth")
        scrollbar = page.get_by_role("slider", name="横向滚动结果对比表")
        playwright.expect(scrollbar).to_be_visible()
        assert scrollbar.bounding_box()["y"] < matrix.bounding_box()["y"]
        scrollbar.press("End")
        page.wait_for_function("""() => {
            const matrix = document.querySelector("#matrixViewport");
            return matrix.scrollLeft === matrix.scrollWidth - matrix.clientWidth;
        }""")
        scrollbar.press("Home")
        page.wait_for_function('document.querySelector("#matrixViewport").scrollLeft === 0')
        matrix.hover(position={"x": 50, "y": 60})
        page.mouse.wheel(2000, 0)
        page.wait_for_function("""() => {
            const matrix = document.querySelector("#matrixViewport");
            return matrix.scrollLeft >= matrix.scrollWidth - matrix.clientWidth - 1;
        }""")
        playwright.expect(scrollbar).to_have_value(scrollbar.get_attribute("max"))
        rightmost_header = page.locator(".comparison-table thead th").last.bounding_box()
        viewport = matrix.bounding_box()
        assert rightmost_header["x"] + rightmost_header["width"] <= viewport["x"] + viewport["width"] + 1
        page.keyboard.down("Shift")
        page.mouse.wheel(0, -2000)
        page.keyboard.up("Shift")
        page.wait_for_function('document.querySelector("#matrixViewport").scrollLeft === 0')
        playwright.expect(scrollbar).to_have_value("0")
        page.set_viewport_size({"width": 1550, "height": 1000})
        playwright.expect(scrollbar).to_be_hidden()
        choose_source(page, "benchmark:test")
        playwright.expect(page.locator(".column-title")).to_have_text(["样本", "Method B", "Method A"])
        page.locator("#sampleLayoutSelect").select_option("split")
        page.get_by_role("button", name="编辑列名 Method A", exact=True).click()
        page.get_by_role("textbox", name="列名").fill("自定义方法 A")
        page.get_by_role("textbox", name="列名").press("Enter")
        headers = page.locator(".column-title").all_text_contents()
        assert headers[0] == "样本文本" and "输入 / 参考图" in headers
        assert headers.index("Method B") < headers.index("自定义方法 A")
        page.evaluate("""() => {
            window.drawnExportText = [];
            const context = (globalThis.OffscreenCanvasRenderingContext2D || CanvasRenderingContext2D).prototype;
            const original = context.fillText;
            context.fillText = function (text, ...args) {
                window.drawnExportText.push(text);
                return original.call(this, text, ...args);
            };
        }""")
        page.locator("#exportBoardBtn").click()
        playwright.expect(page.locator("#exportColumnLabels")).to_be_checked()
        page.locator("#exportQuality").select_option("0.85")
        playwright.expect(page.locator("#boardExportSize")).to_contain_text("MB")
        playwright.expect(page.locator("#downloadBoardBtn")).to_have_text("下载 JPEG")
        playwright.expect(page.locator("#downloadBoardBtn")).to_be_enabled()
        assert set(headers + ["first case", "second case"]).issubset(page.evaluate("window.drawnExportText"))
        with page.expect_download() as event: page.locator("#downloadBoardBtn").click()
        assert event.value.suggested_filename.endswith(".jpg")
        page.locator("#exportQuality").select_option("html")
        table_preview = page.locator("#boardExportTablePreview")
        playwright.expect(table_preview.locator("th .column-title")).to_have_text(headers)
        playwright.expect(page.locator("#exportAspectRatio")).to_be_hidden()
        html_button = page.get_by_role("button", name="下载 HTML")
        playwright.expect(html_button).to_be_enabled()
        with page.expect_download() as event:
            html_button.click()
        path = tmp_path / "comparison.html"
        event.value.save_as(path)
        offline = browser.new_context(offline=True).new_page()
        offline.goto(path.as_uri())
        playwright.expect(offline.locator(".comparison-table th .column-title")).to_have_text(headers)
        playwright.expect(offline.locator(".comparison-table .sample-column strong")).to_have_text(["1", "2"])
        playwright.expect(offline.locator(".sample-column .row-tags").first).to_contain_text("T2I")
        playwright.expect(offline.locator(".sample-prompt").first).to_have_text("first case")
        picture = offline.locator(".cell-image-button img").first
        assert picture.evaluate("image => image.src.startsWith('data:image/') && image.naturalWidth > 0")
        offline.locator(".cell-details summary").first.click()
        playwright.expect(offline.locator(".cell-details").first).to_contain_text("生成耗时 2.50 秒")
        offline.context.close()
        page.locator("#closeBoardExportBtn").click()
        page.locator("[data-cell-image]").select_option("1")
        page.get_by_role("button", name="选择行 1", exact=True).click()
        page.get_by_role("button", name="选择行 2", exact=True).click(modifiers=["Control"])
        page.get_by_role("button", name="复制所选到 Canvas").click()
        playwright.expect(page.locator("#compareCopyStatus")).to_contain_text("已复制 2 行")
        copied_rows = page.evaluate("JSON.parse(localStorage.getItem('canvas-board-table-clipboard:v1'))")
        assert copied_rows["column_labels"] == headers
        assert copied_rows["rows"][0]["cells"][0]["text"] == "1\nfirst case"
        method_a = page.get_by_role("button", name="选择列 自定义方法 A", exact=True)
        method_b = page.get_by_role("button", name="选择列 Method B", exact=True)
        method_b.click()
        method_a.click()
        playwright.expect(method_b).to_have_attribute("aria-pressed", "true")
        method_b.click()
        playwright.expect(method_b).to_have_attribute("aria-pressed", "false")
        playwright.expect(method_a).to_have_attribute("aria-pressed", "true")
        page.keyboard.press("Control+c")
        playwright.expect(page.locator("#compareCopyStatus")).to_contain_text("已复制 1 列")
        fragment = page.evaluate("JSON.parse(localStorage.getItem('canvas-board-table-clipboard:v1'))")
        assert fragment["axis"] == "column" and len(fragment["rows"]) == 2
        assert fragment["column_labels"] == ["自定义方法 A"]
        assert all(len(row["cells"]) == 1 and row["cells"][0]["provenance"]["pipeline"] == "a" for row in fragment["rows"])
        assert fragment["rows"][0]["cells"][0]["url"].endswith("generated_1.png")
        method_a.click()
        playwright.expect(page.locator("#copySelectionCanvasBtn")).to_be_disabled()
        board_store = CanvasStore(tmp_path / "boards")
        imported = []

        def import_board(route):
            board = board_store.create(CanvasLayout.model_validate(route.request.post_data_json))
            imported.append(board)
            route.fulfill(json=board)

        page.route("**/api/canvas/boards", import_board)
        page.route("**/canvas", lambda route: route.fulfill(body="Canvas"))
        page.locator("#importCanvasBtn").click()
        page.wait_for_url("**/canvas#*")
        assert len(imported) == 1 and page.url.endswith("#" + imported[0]["id"])
        rows = imported[0]["rows"]
        assert len(rows) == 2 and rows[0]["label"] == ""
        assert imported[0]["column_labels"] == headers
        assert rows[0]["cells"][0]["text"] == "1\nfirst case"
        a_cell = rows[0]["cells"][headers.index("自定义方法 A")]
        assert a_cell["provenance"]["pipeline"] == "a" and a_cell["url"].endswith("generated_1.png")
        assert a_cell["caption"] == ""
        assert not errors
        browser.close()
