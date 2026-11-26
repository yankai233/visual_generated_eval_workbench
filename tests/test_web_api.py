import json
from types import SimpleNamespace

from fastapi.testclient import TestClient
from PIL import Image

from src.web.server import create_app
from src.utils.paths import CONFIG_ROOT


def test_bootstrap_and_native_benchmark_api() -> None:
    with TestClient(create_app()) as client:
        bootstrap = client.get("/api/bootstrap")
        assert bootstrap.status_code == 200
        benchmarks = {
            item["name"]: item
            for item in bootstrap.json()["benchmarks"]
        }
        assert benchmarks["t2i"]["sample_count"] == 5
        assert benchmarks["ti2i"]["sample_count"] == 4
        assert benchmarks["multi_reference"]["sample_count"] == 5
        assert benchmarks["t2i"]["task_types"] == ["T2I"]
        assert benchmarks["ti2i"]["task_types"] == ["TI2I"]
        assert benchmarks["multi_reference"]["task_types"] == ["MultiReference"]

        samples = client.get(
            "/api/benchmarks/multi_reference/samples", params={"language": "en"}
        )
        assert samples.status_code == 200
        first = samples.json()["samples"][0]
        assert first["task_type"] == "MultiReference"
        assert len(first["input_image_urls"]) >= 2
        assert first["prompt"].startswith("Create")


def test_auto_relight_sample_removal_archives_only_its_record(tmp_path, monkeypatch) -> None:
    root = tmp_path / "assets" / "GenBench"
    monkeypatch.setattr("src.web.server.BENCHMARK_ROOT", root)
    monkeypatch.setattr("src.web.server.GEN_OUTPUT_ROOT", tmp_path / "gen")
    photo = root / "auto_relight_s" / "one"
    photo.mkdir(parents=True)
    for name in ("source_image.png", "target_image.png"):
        Image.new("RGB", (64, 64)).save(photo / name)
    original = {
        "id": "one", "task_type": "TI2I", "input_images": ["source_image.png"],
        "extra": {"preview_images": [{"path": "one/target_image.png", "label": "参考图"}]},
    }
    (photo / "info.json").write_text(json.dumps(original))
    other = root / "other" / "one"
    other.mkdir(parents=True)
    (other / "info.json").write_text('{"id": "one"}')
    endpoint = "/api/benchmarks/auto_relight_s/samples"
    with TestClient(create_app()) as client:
        rows = client.get(endpoint).json()["samples"]
        assert rows[0]["input_images"] == ["source_image.png"]
        assert rows[0]["preview_images"][0]["url"].endswith("/target_image.png")
        assert client.delete("/api/benchmarks/other/samples/one").status_code == 404
        assert client.delete(f"{endpoint}/%2e%2e").status_code == 404
        assert client.delete(f"{endpoint}/one").json() == {"id": "one", "sample_count": 0}
        assert client.delete(f"{endpoint}/one").status_code == 404
        assert client.get(endpoint).json()["samples"] == []
        assert client.get("/files/benchmarks/auto_relight_s/one/source_image.png").status_code == 200
        assert client.get("/api/benchmarks/other/samples").json()["samples"][0]["id"] == "one"
        assert {
            "name": "auto_relight_s", "sample_count": 0, "task_types": [], "deletable": True,
        } in client.get("/api/bootstrap").json()["benchmarks"]
    archived, = (tmp_path / "logs" / "benchmark-sample-archive" / "auto_relight_s").glob("one-*.json")
    assert json.loads(archived.read_text()) == original


def test_index_and_static_assets_are_served() -> None:
    with TestClient(create_app()) as client:
        homepage = client.get("/").text
        assert "图像生成可视化评估工作台" in homepage
        assert 'href="/compare"' in homepage
        assert 'id="timingBtn"' in homepage
        assert "data-auxiliary-trigger" in homepage
        assert client.get("/tools").status_code == 200
        assert client.get("/static/auxiliary-window.js").status_code == 200
        assert client.get("/static/auxiliary-window.css").status_code == 200
        assert client.get("/static/tools.js").status_code == 200
        assert client.get("/static/tools.css").status_code == 200
        assert client.get("/compare").status_code == 200
        assert client.get("/static/compare.js").status_code == 200
        assert client.get("/static/compare.css").status_code == 200
        assert client.get("/static/app.js").status_code == 200
        assert client.get("/static/styles.css").status_code == 200
        assert client.get("/static/workbench.css").status_code == 200


def test_temporary_yaml_is_validated_and_used_without_changing_saved_config(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("src.web.server.GEN_OUTPUT_ROOT", tmp_path / "gen")
    path = CONFIG_ROOT / "demo" / "default" / "config.yaml"
    original = path.read_bytes()
    app = create_app()
    submitted = {}

    def capture_submit(**kwargs):
        submitted.update(kwargs)
        return SimpleNamespace(snapshot=lambda: {"id": "temporary-config-test", "results": []})

    app.state.job_manager.submit = capture_submit
    with TestClient(app) as client:
        invalid = client.post("/api/pipelines/demo/validate-config", json={"content": "- invalid"})
        assert invalid.status_code == 400
        valid = client.post("/api/pipelines/demo/validate-config", json={"content": "step_delay: 0.125"})
        assert valid.status_code == 200
        response = client.post("/api/jobs", json={
            "input_mode": "custom",
            "custom_samples": [{"id": "sample", "prompt": "a tree"}],
            "pipelines": [{"pipeline": "demo", "config_name": "default", "gpu_ids": ["cpu"], "config_yaml": "step_delay: 0.125"}],
        })
        assert response.status_code == 201
        assert submitted["configs"][("demo", "default")]["step_delay"] == 0.125
        assert path.read_bytes() == original

