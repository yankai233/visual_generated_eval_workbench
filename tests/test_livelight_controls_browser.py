"""Light editor gestures, config defaults, persistence and submitted model input."""
import io
import os

import pytest
from PIL import Image

pytestmark = pytest.mark.skipif(not os.environ.get("WORKBENCH_BROWSER_URL"),
                               reason="requires running workbench and Playwright")


def test_light_editor_drag_color_intensity_depth_persistence_and_benchmark_scope():
    from playwright.sync_api import sync_playwright, expect

    defaults = {"u": 0.15, "v": 0.25, "z_rel": 0.8, "color": [0.3, 0.5, 0.7], "intensity": 0.6}
    alternate = {"u": 0.6, "v": 0.7, "z_rel": 1.1, "color": [1, 1, 1], "intensity": 1.2}
    info = {"name": "livelight", "display_name": "LiveLight", "group": "Relighting",
            "supported_tasks": ["LightGuidedRelighting"], "supported_devices": ["cuda"],
            "max_reference_images": 1, "default_num_inference_steps": 4, "requires_prompt": False,
            "configs": ["default", "alternate"], "config_statuses": {
                "default": {"available": True, "issues": [], "lighting_defaults": defaults},
                "alternate": {"available": True, "issues": [], "lighting_defaults": alternate}}}
    other = {**info, "name": "ic_light_fc", "display_name": "IC-Light", "requires_prompt": True, "supported_tasks": ["Relighting"]}
    bootstrap = {"pipelines": [info, other], "gpus": [{"id": "0", "name": "Test GPU", "memory_free_mb": 8000}],
                 "cuda": {"available": True}, "jobs": [], "benchmarks": [{"name": "light-fixed", "sample_count": 1}]}
    buffer = io.BytesIO()
    Image.new("RGB", (320, 480), "#839d85").save(buffer, format="PNG")
    uploaded = {"name": "portrait.png", "mimeType": "image/png", "buffer": buffer.getvalue()}
    posts, jobs = [], []

    def submit(route):
        posts.append(route.request.post_data_json)
        job = {"id": f"light-editor-{len(posts)}", "status": "completed", "total": 1, "completed": 1,
               "succeeded": 1, "failed": 0, "progress": 1, "results": [], "errors": [], "active": {}}
        jobs.append(job)
        route.fulfill(status=201, json=job)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1500, "height": 1050})
        errors = []; page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.EventSource=class {close(){}};")
        page.route("**/api/bootstrap", lambda route: route.fulfill(json={**bootstrap, "jobs": jobs}))
        page.route("**/api/uploads", lambda route: route.fulfill(json={"path": ".uploads/mock/portrait.png", "url": "/mock-portrait.png"}))
        page.route("**/mock-portrait.png", lambda route: route.fulfill(body=buffer.getvalue(), content_type="image/png"))
        page.route("**/api/jobs", submit)
        page.route("**/api/benchmarks/light-fixed/samples?*", lambda route: route.fulfill(json={"samples": [{
            "id": "fixed-1", "task_type": "LightGuidedRelighting", "prompt": "fixed light", "input_images": ["portrait.png"],
            "input_image_urls": ["/mock-portrait.png"], "extra": {"relighting": {"u": 0.01}}}]}))
        page.goto(os.environ["WORKBENCH_BROWSER_URL"], wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        expect(workspace.locator("#taskType")).to_have_value("LightGuidedRelighting")
        expect(workspace.locator("#liveLightControls")).to_be_visible()
        expect(workspace.locator("#relightOptions")).to_be_hidden()
        workspace.locator("#imageInput").set_input_files(uploaded)
        expect(workspace.locator("#referenceCount")).to_have_text("已上传 1/1 张参考图")
        expect(workspace.locator("#editLiveLight")).to_be_in_viewport()
        workspace.locator("#editLiveLight").click()
        dialog = workspace.locator("#liveLightDialog")
        expect(dialog).to_be_visible()
        expect(dialog.locator("#liveLight-u")).to_have_value("0.15")
        plane = dialog.locator("#liveLightPlane").bounding_box()
        assert plane["width"] / plane["height"] == pytest.approx(320 / 480, abs=0.01)
        def values():
            return {key: float(dialog.locator(f"#liveLight-{key}").input_value()) for key in ["u", "v", "z_rel"]}

        def axis_drag(key, dx, dy):
            path = dialog.locator(f'[data-light-axis="{key}"] .livelight-axis-hit')
            point = path.evaluate("""el => { const p = el.getPointAtLength(el.getTotalLength() / 2);
                const q = new DOMPoint(p.x, p.y).matrixTransform(el.getScreenCTM());
                return {x: q.x, y: q.y}; }""")
            page.mouse.move(point["x"], point["y"])
            page.mouse.down()
            # Pressing an axis must not teleport the bulb to the handle.
            pressed = values()
            page.mouse.move(point["x"] + dx, point["y"] + dy, steps=8)
            page.mouse.up()
            return pressed

        before = values()
        assert axis_drag("u", 40, 30) == before
        assert values() == {**before, "u": pytest.approx(before["u"] + 40 / plane["width"], abs=.002)}
        before = values()
        assert axis_drag("v", 25, 35) == before
        assert values() == {**before, "v": pytest.approx(before["v"] + 35 / plane["height"], abs=.002)}
        before = values()
        bulb = dialog.locator(".livelight-bulb")
        original_size = bulb.bounding_box()["width"]
        # Read the displayed Z direction: handles turn inward near image boundaries.
        z = dialog.locator('[data-light-axis="z_rel"] .livelight-axis-hit').evaluate("""el => {
            const p = el.getPointAtLength(el.getTotalLength()); return {x:p.x/72, y:p.y/72}; }""")
        assert axis_drag("z_rel", -z["x"] * 60, -z["y"] * 60) == before
        near = values()
        assert near == {**before, "z_rel": pytest.approx(before["z_rel"] - .5, abs=.002)}
        assert bulb.bounding_box()["width"] > original_size
        assert float(dialog.locator("#liveLight-z_rel-range").input_value()) == pytest.approx(near["z_rel"], abs=.01)
        axis_drag("z_rel", z["x"] * 120, z["y"] * 120)
        assert values() == {**before, "z_rel": pytest.approx(near["z_rel"] + 1, abs=.002)}
        assert bulb.bounding_box()["width"] < original_size
        dialog.locator("#liveLight-z_rel").fill("0.1")
        assert bulb.bounding_box()["width"] > original_size
        # Boundary handles remain on-screen, and depth remains positive.
        dialog.locator("#liveLight-u").fill("1")
        dialog.locator("#liveLight-v").fill("1")
        for key in ["u", "v", "z_rel"]:
            expect(dialog.locator(f'[data-light-axis="{key}"]')).to_be_in_viewport()
        dialog.locator('[data-light-axis="z_rel"]').focus()
        page.keyboard.press("ArrowDown")
        expect(dialog.locator("#liveLight-z_rel")).to_have_value("0.11")
        dialog.locator("#resetLiveLight").click()
        marker = dialog.locator("#liveLightMarker").bounding_box()
        page.mouse.move(marker["x"] + marker["width"] / 2, marker["y"] + marker["height"] / 2)
        page.mouse.down()
        page.mouse.move(plane["x"] + plane["width"] * 0.82, plane["y"] + plane["height"] * 0.3, steps=8)
        page.mouse.up()
        assert float(dialog.locator("#liveLight-u").input_value()) == pytest.approx(0.82, abs=0.003)
        assert float(dialog.locator("#liveLight-v").input_value()) == pytest.approx(0.3, abs=0.003)
        dialog.locator("#liveLight-z_rel-range").focus(); page.keyboard.press("End")
        expect(dialog.locator("#liveLight-z_rel")).to_have_value("2")
        dialog.locator("#liveLight-z_rel").fill("1.25")
        dialog.locator("#liveLight-intensity-range").focus(); page.keyboard.press("End")
        expect(dialog.locator("#liveLight-intensity")).to_have_value("3")
        dialog.locator("#liveLight-intensity").fill("1.4")
        dialog.locator("#liveLightHex").fill("#ff8040")
        expect(dialog.locator("#liveLightColor")).to_have_value("#ff8040")
        dialog.locator("#liveLight-u").fill("1.2")
        expect(dialog.locator("#applyLiveLight")).to_be_disabled()
        dialog.locator("#liveLight-u").fill("0.82")
        dialog.locator("#applyLiveLight").click()
        expect(dialog).not_to_be_visible()
        expect(workspace.locator("#liveLightSummary")).to_contain_text("亮度 1.40")
        workspace.locator("#editLiveLight").click()
        dialog.locator("#resetLiveLight").click()
        expect(dialog.locator("#liveLight-u")).to_have_value("0.15")
        dialog.locator("#discardLiveLight").click()
        workspace.locator("#editLiveLight").click()
        expect(dialog.locator("#liveLight-u")).to_have_value("0.82")
        dialog.locator("#liveLightCancel").click()
        workspace.locator("#runBtn").click()
        expect(workspace.locator("#runBtn")).to_be_enabled()
        assert posts[-1]["custom_samples"][0]["task_type"] == "LightGuidedRelighting"
        assert "ic_light" not in posts[-1]["custom_samples"][0]["extra"]
        submitted = posts[-1]["custom_samples"][0]["extra"]["relighting"]
        assert submitted == {"u": 0.82, "v": pytest.approx(0.3, abs=0.003), "z_rel": 1.25,
                             "intensity": 1.4, "color": [1, 128 / 255, 64 / 255]}
        page.reload(wait_until="networkidle")
        workspace = page.locator("pipeline-workspace").first
        expect(workspace.locator("#referenceCount")).to_have_text("已上传 1/1 张参考图")
        workspace.locator("#editLiveLight").click()
        dialog = workspace.locator("#liveLightDialog")
        expect(dialog.locator("#liveLight-u")).to_have_value("0.82")
        expect(dialog.locator("#liveLight-z_rel")).to_have_value("1.25")
        dialog.locator("#liveLightMarker").focus(); page.keyboard.press("ArrowLeft")
        expect(dialog.locator("#liveLight-u")).to_have_value("0.81")
        page.keyboard.press("Escape")
        workspace.locator("[data-action=config]").select_option("alternate")
        workspace.locator("#editLiveLight").click()
        expect(dialog.locator("#liveLight-u")).to_have_value("0.6")
        dialog.locator("#liveLightCancel").click()
        workspace.locator("[data-mode=benchmark]").click()
        expect(workspace.locator("#liveLightControls")).not_to_be_visible()
        workspace.locator("#runBtn").click()
        expect(workspace.locator("#runBtn")).to_be_enabled()
        assert posts[-1]["input_mode"] == "benchmark" and posts[-1]["custom_samples"] == []
        workspace.locator("[data-mode=custom]").click()
        workspace.locator("[data-action=pipeline]").select_option("ic_light_fc")
        expect(workspace.locator("#liveLightControls")).to_be_hidden()
        expect(workspace.locator("#relightOptions")).to_be_visible()
        expect(workspace.locator("#taskType")).to_have_value("Relighting")
        workspace.locator("[data-action=pipeline]").select_option("livelight")
        expect(workspace.locator("#taskType")).to_have_value("LightGuidedRelighting")
        expect(workspace.locator("#liveLightControls")).to_be_visible()
        # Existing sessions had T2I/Relighting/TI2I selected and hid the controls.
        for legacy in ["T2I", "Relighting", "TI2I"]:
            page.evaluate("""task => { const key = 'visual-gen-eval-workspaces-v1';
                const saved = JSON.parse(sessionStorage.getItem(key));
                saved[0].fields.taskType = task;
                sessionStorage.setItem(key, JSON.stringify(saved)); }""", legacy)
            page.reload(wait_until="networkidle")
            workspace = page.locator("pipeline-workspace").first
            expect(workspace.locator("#taskType")).to_have_value("LightGuidedRelighting")
            expect(workspace.locator("#liveLightControls")).to_be_visible()
            expect(workspace.locator("#referenceCount")).to_have_text("已上传 1/1 张参考图")
        assert not errors
        browser.close()
