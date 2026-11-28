from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from src.data.result_catalog import ResultCatalog
from src.data.sample_identity import atomic_json
from src.data.schemas import SampleModel
from src.tools.canvas_store import CanvasCell, CanvasConflict, CanvasLayout, CanvasRow, CanvasStore
from src.web.canvas_board import canvas_board_router
from test_comparison import add_result


def test_ragged_layout_persistence_conflicts_and_original_files(tmp_path):
    store = CanvasStore(tmp_path / "boards")
    layout = CanvasLayout(title="消融 / 方法 / 输入混排", rows=[
        CanvasRow(cells=[CanvasCell(kind="image", url="/files/output/a.png", caption="输入"), CanvasCell(kind="text", text="移除模块 A")]),
        CanvasRow(cells=[CanvasCell()]), CanvasRow(cells=[]),
    ])
    board = store.create(layout)
    assert [len(row["cells"]) for row in board["rows"]] == [2, 1, 0]
    assert CanvasStore(store.root).read(board["id"]) == board
    changed = layout.model_copy(update={"title": "重命名"})
    saved = store.save(board["id"], changed, board["revision"])
    assert saved["revision"] == 2
    with pytest.raises(CanvasConflict):
        store.save(board["id"], layout, 1)
    with pytest.raises(CanvasConflict):
        store.delete(board["id"], 1)
    assert store.list_boards()[0]["title"] == "重命名"
    store.delete(board["id"], 2)
    assert store.list_boards() == []
    with pytest.raises(ValueError):
        store.read("../outside")


@pytest.mark.parametrize("url", ["javascript:alert(1)", "https://example.com/image.png", "//host/image.png",
                                "/files/output/../secret.png", "/files/output/%2e%2e/secret.png", "/etc/passwd"])
def test_board_rejects_nonplatform_image_urls(url):
    with pytest.raises(ValidationError):
        CanvasCell(kind="image", url=url)


def test_board_rejects_duplicate_cell_ids():
    cell = CanvasCell()
    with pytest.raises(ValidationError):
        CanvasLayout(rows=[CanvasRow(cells=[cell]), CanvasRow(cells=[cell])])


def test_canvas_api_asset_variants_and_input_output_selection(tmp_path: Path):
    root = tmp_path / "output" / "gen"
    benchmarks = tmp_path / "benchmarks"
    image = benchmarks / "example" / "input.png"
    image.parent.mkdir(parents=True)
    Image.new("RGB", (64, 64), "red").save(image)
    atomic_json(image.parent / "manifest.json", {"samples": [{"id": "a", "task_type": "TI2I", "prompt": "source", "input_images": ["input.png"]}]})
    sample = SampleModel(id="a", task_type="TI2I", prompt="source", input_images=[str(image)])
    add_result(root, "method", "001", sample, "benchmark:example", config="full", image_count=2)
    add_result(root, "method", "002", sample, "benchmark:example", config="without_a")
    add_result(root, "other", "003", sample, "benchmark:example")
    app = FastAPI()
    app.include_router(canvas_board_router(CanvasStore(tmp_path / "boards"), ResultCatalog(root, benchmarks)))
    with TestClient(app) as client:
        assert client.get("/canvas").status_code == 200
        catalog = client.get("/api/canvas/catalog").json()
        assert catalog["methods"][0]["configs"] == ["full", "without_a"]
        assets = client.get("/api/canvas/assets", params={"pipeline": "method", "config": "full"}).json()
        assert assets["total"] == 2
        assert assets["assets"][0]["provenance"]["run_id"] == "001"
        assert client.get("/api/canvas/assets", params={"run": "002"}).json()["total"] == 1
        assert client.get("/api/canvas/assets", params={"page_size": 1, "page": 2}).json()["pages"] == 4
        inputs = client.get("/api/canvas/assets", params={"kind": "input", "run": "002"}).json()
        assert inputs["total"] == 1 and inputs["assets"][0]["provenance"]["role"] == "input"
        benchmark = client.get("/api/canvas/assets", params={"kind": "benchmark", "benchmark": "example"}).json()
        assert benchmark["assets"][0]["url"] == "/files/benchmarks/example/input.png"
        assert client.get("/api/canvas/assets", params={"query": "nonexistent"}).json()["total"] == 0
        board = client.post("/api/canvas/boards", json={"title": "comparison", "rows": []}).json()
        path = f"/api/canvas/boards/{board['id']}"
        assert client.put(path, json={**board, "title": "edited"}).status_code == 200
        assert client.put(path, json=board).status_code == 409
        assert client.get(path).json()["title"] == "edited"
        next_board = client.post("/api/canvas/boards", json={"title": "next", "rows": []}).json()
        deleted = client.delete(path, params={"revision": 2})
        assert deleted.status_code == 200
        assert deleted.json()["boards"][0]["id"] == next_board["id"]
        assert deleted.json()["next_board"] == next_board
        assert image.is_file()
        assert len(list(root.glob("*/*/*/result.json"))) == 3


def test_board_text_style_persists_and_rejects_unsafe_or_invalid_values(tmp_path):
    payload={'title':'Typography','text_styles':{'caption':{'align':'center','font_size':22,'font_family':'serif'}},'rows':[{'label':'Title','row_label_style':{'align':'right','font_size':28,'font_family':'sans'},'cells':[{'caption':'Caption','caption_style':{'align':'center','font_size':18,'font_family':'handwriting'}}]}]}
    store=CanvasStore(tmp_path/'boards');board=store.create(CanvasLayout.model_validate(payload))
    assert store.read(board['id'])['text_styles']['caption']==payload['text_styles']['caption']
    assert store.read(board['id'])['rows'][0]['cells'][0]['caption_style']['font_family']=='handwriting'
    for change in [{'align':'justify'},{'font_size':100},{'font_size':0},{'font_family':'url(https://example.org/font)'}]:
        with pytest.raises(ValidationError):CanvasLayout.model_validate({'text_styles':{'caption':change}})
