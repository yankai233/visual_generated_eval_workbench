import json
import os
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from src.data.result_catalog import ResultCatalog
from src.data.schemas import SampleModel
from src.tools.canvas_store import CanvasLayout, CanvasStore
from src.web.canvas_board import canvas_board_router
from src.web.comparison import comparison_router
from src.web.folder_organizer import folder_organizer_router
from test_comparison import add_result


def test_folder_moves_preserve_builtin_identity_and_reject_cycles(tmp_path):
    app = FastAPI()
    app.include_router(folder_organizer_router(tmp_path))
    endpoint = "/api/folder-organizer/benchmark"
    builtin = 'default:["重打光"]'
    with TestClient(app) as client:
        outer = client.post(endpoint, json={"action": "create", "kind": "folder", "label": "评测"}).json()["target"]
        child = client.post(endpoint, json={
            "action": "create", "kind": "folder", "parent": builtin, "label": "人像",
        }).json()["target"]
        client.post(endpoint, json={"action": "rename", "kind": "folder", "id": builtin, "label": "摄影"}).raise_for_status()
        client.post(endpoint, json={"action": "move", "kind": "folder", "id": builtin, "parent": outer}).raise_for_status()
        client.post(endpoint, json={"action": "move", "kind": "entry", "id": "original", "parent": child}).raise_for_status()
        cycle = client.post(endpoint, json={"action": "move", "kind": "folder", "id": outer, "parent": child})
        assert cycle.status_code == 400
        directory = client.get(endpoint).json()
        assert directory["folders"][builtin] == {"parent": outer, "label": "摄影"}
        assert directory["entries"] == {"original": {"parent": child}}
        assert client.get("/api/folder-organizer/canvas").json() == {"folders": {}, "entries": {}}


def test_batch_folder_edits_are_atomic_and_restore_original_positions(tmp_path):
    app = FastAPI()
    app.include_router(folder_organizer_router(tmp_path))
    endpoint = "/api/folder-organizer/benchmark"
    items = [{"kind": "entry", "id": "one", "label": "样本一"},
             {"kind": "folder", "id": 'default:["重打光"]'}]
    with TestClient(app) as client:
        parent = client.post(endpoint, json={"action": "create", "kind": "folder", "label": "实验"}).json()["target"]
        response = client.post(endpoint, json={"action": "move", "items": items + [{"kind": "folder", "id": parent}], "parent": parent})
        assert response.status_code == 400
        assert client.get(endpoint).json()["entries"] == {}
        moved = client.post(endpoint, json={"action": "move", "items": items, "parent": parent}).json()["directory"]
        assert moved["entries"]["one"]["parent"] == parent
        assert moved["folders"][items[1]["id"]]["parent"] == parent
        trashed = client.post(endpoint, json={"action": "delete", "items": items}).json()["directory"]
        assert trashed["entries"]["one"] == {"deleted": True, "parent": parent, "trash_label": "样本一"}
        assert trashed["folders"][items[1]["id"]]["deleted"] is True
        assert client.post(endpoint, json={"action": "restore", "items": items}).json()["directory"] == moved


def test_results_keep_original_folder_and_new_sources_inherit_current_benchmark_path(tmp_path):
    directories = tmp_path / "directories"
    gen = tmp_path / "gen"
    benchmark_root = tmp_path / "benchmarks"
    app = FastAPI()
    app.include_router(folder_organizer_router(directories, ResultCatalog(gen, benchmark_root)))
    bench_api = "/api/folder-organizer/benchmark"
    result_api = "/api/folder-organizer/results"
    sample = SampleModel(id="one", prompt="样本")

    def save(name):
        add_result(gen, "demo", "001", sample, f"benchmark:{name}")

    def parent(directory, name):
        return directory["folders"][directory["entries"][name]["parent"]]

    directories.mkdir()
    (directories / "benchmark.json").write_text(json.dumps({
        "folders": {"original": {"label": "实验", "parent": 'default:["文生图"]'}},
        "entries": {"old": {"label": "旧设置", "parent": "original"},
                    "fresh": {"parent": "original"}, "later": {"parent": "original"}},
    }))
    save("old")
    with TestClient(app) as client:
        def rename(endpoint, folder, label):
            client.post(endpoint, json={"action": "rename", "kind": "folder", "id": folder, "label": label}).raise_for_status()

        original = client.get(result_api).json()
        assert parent(original, "old")["label"] == "实验"
        assert original["entries"]["old"]["label"] == "旧设置"
        assert "fresh" not in original["entries"]
        rename(bench_api, "original", "新 Benchmark")
        assert client.get(result_api).json() == original
        rename(result_api, "original", "旧结果")
        assert parent(client.get(bench_api).json(), "old")["label"] == "新 Benchmark"

        save("fresh")
        # Capture the previously saved result before changing Benchmarks, without visiting results first.
        rename(bench_api, "original", "更新 Benchmark")
        save("later")
        results = client.get(result_api).json()
        assert parent(results, "old")["label"] == "旧结果"
        assert parent(results, "fresh")["label"] == "新 Benchmark"
        assert parent(results, "later")["label"] == "更新 Benchmark"

        mixed = benchmark_root / "mixed"
        mixed.mkdir(parents=True)
        Image.new("RGB", (8, 8)).save(mixed / "input.png")
        (mixed / "manifest.json").write_text(json.dumps({"samples": [sample.model_dump(), {
            "id": "two", "task_type": "TI2I", "input_images": ["input.png"], "prompt": "样本",
        }]}))
        save("mixed")
        assert parent(client.get(result_api).json(), "mixed")["label"] == "多任务"


@pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"), reason="requires running workbench and Playwright")
def test_right_click_organizers_keep_benchmark_results_and_canvas_separate(tmp_path):
    runtime_api = pytest.importorskip("playwright.sync_api")
    benchmark = "folder_test"
    bench_root = tmp_path / "benchmarks"
    (bench_root / benchmark).mkdir(parents=True)
    sample = SampleModel(id="one", task_type="T2I", prompt="sample")
    (bench_root / benchmark / "manifest.json").write_text(json.dumps({"samples": [sample.model_dump()]}))
    gen = tmp_path / "gen"
    store = CanvasStore(tmp_path / "boards")
    board = store.create(CanvasLayout(title="测试画布"))
    catalog = ResultCatalog(gen, bench_root)
    app = FastAPI()
    app.include_router(folder_organizer_router(tmp_path / "directories", catalog))
    app.include_router(comparison_router(catalog))
    app.include_router(canvas_board_router(store, catalog))

    @app.get("/api/bootstrap")
    def bootstrap():
        return {"pipelines": [], "gpus": [], "cuda": {"available": False}, "jobs": [],
                "benchmarks": [{"name": benchmark, "task_types": ["T2I"], "sample_count": 1}]}

    @app.get("/api/benchmarks/{name}/samples")
    def samples(name: str):
        assert name == benchmark
        return {"samples": [sample.model_dump()]}

    with TestClient(app) as client, runtime_api.sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True, args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 1480, "height": 1000})
        page = context.new_page()
        expect = runtime_api.expect

        def route_api(route):
            url = urlsplit(route.request.url)
            response = client.request(route.request.method, url.path + ("?" + url.query if url.query else ""),
                                      content=route.request.post_data or None,
                                      headers={"Content-Type": "application/json"})
            route.fulfill(status=response.status_code, body=response.content, content_type=response.headers["content-type"])

        for pattern in ("**/api/bootstrap", f"**/api/benchmarks/{benchmark}/samples?*", "**/api/comparison/**",
                        "**/api/canvas/**", "**/api/folder-organizer/**"):
            context.route(pattern, route_api)

        def action(target, name, value):
            target.click(button="right")
            page.get_by_role("menuitem", name=name, exact=True).click()
            dialog = page.get_by_role("dialog")
            if name == "移动到…":
                dialog.get_by_label("目标文件夹").select_option(label=value)
            elif name != "删除":
                dialog.get_by_label("名称").fill(value)
            dialog.get_by_role("button", name="确认").click()
            expect(dialog).not_to_be_visible()

        def drag_to_root(source, container):
            source.scroll_into_view_if_needed()
            bounds = source.bounding_box()
            x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 8, y, steps=4)
            target = container.get_by_text("移到根目录", exact=True)
            expect(target).to_be_visible()
            bounds = target.bounding_box()
            x, y = bounds["x"] + bounds["width"] / 2, bounds["y"] + bounds["height"] / 2
            page.mouse.move(x, y, steps=8)
            page.mouse.move(x, y + 1)
            expect(target).to_have_class("organizer-root-drop organizer-drop-target")
            page.mouse.up()
            expect(target).to_have_count(0)

        base = os.environ["WORKBENCH_BROWSER_URL"]
        page.goto(base + "/")
        workspace = page.locator("pipeline-workspace").first
        workspace.locator('[data-mode="benchmark"]').click()
        task = workspace.locator("summary").filter(has_text="文生图")
        action(task, "新建文件夹", "照片实验")
        entry = workspace.locator(f'[data-benchmark-name="{benchmark}"]')
        action(entry, "重命名", "样本别名")
        action(entry, "移动到…", "文生图 / 照片实验")
        folder = workspace.locator(".benchmark-folder").filter(has_text="照片实验").last
        expect(folder.locator(f'[data-benchmark-name="{benchmark}"]')).to_be_visible()
        expect(entry.get_by_role("checkbox")).to_be_checked()
        drag_to_root(entry.locator("strong"), workspace.locator("#benchmarkList"))
        expect(workspace.locator(f'#benchmarkList > [data-benchmark-name="{benchmark}"]')).to_be_visible()
        entry.locator("strong").drag_to(workspace.locator("summary").filter(has_text="照片实验"))
        expect(folder.locator(f'[data-benchmark-name="{benchmark}"]')).to_be_visible()
        expect(entry.get_by_role("checkbox")).to_be_checked()
        entry.locator("strong").click(modifiers=["Control"])
        expect(workspace.get_by_role("checkbox", name="选中 样本别名", exact=True)).to_be_checked()
        entry.locator("strong").click(modifiers=["Control"])
        expect(workspace.get_by_role("checkbox", name="选中 样本别名", exact=True)).not_to_be_checked()
        expect(entry.get_by_role("checkbox", name="选择 Benchmark 样本别名", exact=True)).to_be_checked()
        workspace.get_by_role("button", name="多选", exact=True).click()

        add_result(gen, "demo", "001", sample, f"benchmark:{benchmark}")
        page.goto(base + "/compare")
        expect(page.locator("#sourcePickerButton")).to_contain_text(benchmark)
        page.locator("#sourcePickerButton").click()
        menu = page.locator("#sourcePickerMenu")
        source = menu.locator('[data-source-id="benchmark:folder_test"]')
        expect(source).to_be_visible()
        expect(source.locator("xpath=ancestor::details[1]/summary")).to_contain_text("照片实验")
        action(source, "重命名", "结果别名")
        menu.evaluate("(element) => { element.style.maxHeight = '95px'; element.scrollTop = element.scrollHeight; }")
        assert menu.evaluate("(element) => element.scrollTop") > 0
        toolbar = menu.locator(".organizer-toolbar")
        assert toolbar.bounding_box()["y"] >= menu.bounding_box()["y"]
        menu.evaluate("(element) => { element.style.maxHeight = ''; element.scrollTop = 0; }")
        menu.get_by_role("button", name="新建文件夹", exact=True).click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_label("名称").fill("待整理")
        dialog.get_by_role("button", name="确认").click()
        pending = menu.locator("summary").filter(has_text="待整理")
        expect(pending).to_be_visible()
        source.click(modifiers=["Control"])
        checked = menu.get_by_role("checkbox", name="选中 结果别名", exact=True)
        expect(checked).to_be_checked()
        pending.click(modifiers=["Control"])
        expect(menu.get_by_role("checkbox", name="选中 待整理", exact=True)).to_be_checked()
        expect(menu.get_by_role("status")).to_have_text("已选 2 项")
        assert pending.locator("..").get_attribute("open") is None
        source.click(modifiers=["Control"])
        expect(checked).not_to_be_checked()
        expect(menu.get_by_role("status")).to_have_text("已选 1 项")
        menu.get_by_role("button", name="多选", exact=True).click()
        action(menu.locator('summary').filter(has_text="照片实验"), "重命名", "摄影实验")
        drag_to_root(menu.locator("summary").filter(has_text="摄影实验"), menu)
        expect(menu.locator(":scope > .benchmark-folder > summary").filter(has_text="摄影实验")).to_be_visible()

        page.goto(base + "/canvas#" + board["id"])
        page.get_by_role("button", name="Benchmark 目录").click()
        library = page.locator("#assetFolderMenu")
        expect(library.locator("summary").filter(has_text="摄影实验")).to_have_count(0)
        task_folder = library.locator("summary").filter(has_text="文生图")
        if task_folder.locator("..").get_attribute("open") is None:
            task_folder.click()
        library.locator("summary").filter(has_text="照片实验").click()
        library.get_by_role("button", name="样本别名").click()
        expect(page.locator("#assetBenchmark")).to_have_value(benchmark)
        directory_button = page.get_by_role("button", name="画布目录")
        action(directory_button, "新建文件夹", "报告")
        board_menu = page.locator("#boardFolderMenu")
        board_menu.get_by_role("button", name="测试画布").drag_to(board_menu.locator("summary").filter(has_text="报告"))
        expect(board_menu.locator(".benchmark-folder").get_by_role("button", name="测试画布")).to_be_visible()
        action(board_menu.get_by_role("button", name="测试画布"), "重命名", "汇报画布")
        expect(page.locator("#boardTitle")).to_have_value("汇报画布")
        page.reload()
        expect(page.locator("#boardTitle")).to_have_value("汇报画布")
        directory_button.click()
        expect(board_menu.get_by_role("button", name="汇报画布")).to_be_visible()
        assert store.read(board["id"])["title"] == "汇报画布"

        action(board_menu.locator('summary').filter(has_text="报告"), "新建文件夹", "归档")
        board_menu.get_by_role("button", name="汇报画布", exact=True).click(modifiers=["Control"])
        board_menu.locator("summary").filter(has_text="归档").click(modifiers=["Meta"])
        expect(board_menu.get_by_role("status")).to_have_text("已选 2 项")
        board_menu.get_by_role("button", name="移动到…").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_label("目标文件夹").select_option(label="根目录")
        dialog.get_by_role("button", name="确认").click()
        expect(board_menu.get_by_role("status")).to_have_text("已选 0 项")
        expect(board_menu.locator(":scope > .organizer-selectable").get_by_role("button", name="汇报画布")).to_be_visible()
        board_menu.get_by_role("checkbox", name="选中 汇报画布", exact=True).check()
        board_menu.get_by_role("checkbox", name="选中 归档", exact=True).check()
        board_menu.get_by_role("button", name="删除", exact=True).click()
        dialog.get_by_role("button", name="确认").click()
        expect(board_menu.get_by_role("button", name="汇报画布")).to_have_count(0)
        expect(board_menu.locator("summary").filter(has_text="归档")).to_have_count(0)
        assert store.read(board["id"])["title"] == "汇报画布"
        page.reload()
        directory_button.click()
        board_menu.get_by_role("button", name="已删除", exact=True).click()
        board_menu.get_by_role("button", name="恢复 汇报画布", exact=True).click()
        expect(board_menu.get_by_role("button", name="恢复 汇报画布", exact=True)).to_have_count(0)
        board_menu.get_by_role("button", name="恢复 归档", exact=True).click()
        expect(board_menu.get_by_text("没有已删除的项目")).to_be_visible()
        board_menu.get_by_role("button", name="已删除", exact=True).click()
        expect(board_menu.get_by_role("button", name="汇报画布")).to_be_visible()
        expect(board_menu.locator("summary").filter(has_text="归档")).to_be_visible()

        page.goto(base + "/compare")
        page.locator("#sourcePickerButton").click()
        action(menu.locator("summary").filter(has_text="摄影实验"), "删除", "")
        expect(menu.locator('[data-source-id="benchmark:folder_test"]')).to_have_count(0)
        page.goto(base + "/")
        workspace.locator('[data-mode="benchmark"]').click()
        expect(entry).to_be_visible()
        expect(workspace.locator("#sampleTotal")).to_have_text("1")
        expect(entry).to_contain_text("样本别名")
        page.goto(base + "/compare")
        page.locator("#sourcePickerButton").click()
        menu.get_by_role("button", name="已删除", exact=True).click()
        menu.get_by_role("button", name="恢复 摄影实验", exact=True).click()
        browser.close()
