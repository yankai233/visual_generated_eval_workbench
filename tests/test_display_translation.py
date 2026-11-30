import asyncio
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from src.data.result_catalog import ResultCatalog
from src.data.schemas import SampleModel
from src.tools.canvas_store import CanvasStore
from src.tools.display_translation import DisplayTranslations, benchmark_prompt_text
from src.web.canvas_board import canvas_board_router
from test_comparison import add_result


def test_display_translation_cache_deduplicates_and_keeps_native_bilingual_text(tmp_path, monkeypatch):
    calls = []

    async def translate(text, source, target, *, client):
        calls.append((text, source, target))
        await asyncio.sleep(0)
        return {"text": "柔和补光"}

    monkeypatch.setattr("src.tools.display_translation.translate_text", translate)
    sample = SampleModel(id="one", prompt="Soft fill light", extra={"prompts": {"en": "Soft fill light", "zh": "柔和补光"}})
    assert benchmark_prompt_text(sample) == {"prompt_original": sample.prompt, "prompt_zh": "柔和补光"}
    assert sample.prompt == "Soft fill light"

    async def run():
        path = tmp_path / "display.sqlite3"
        first = DisplayTranslations(path)
        texts = ["Soft fill light", "移除闪光", "img_01.jpg"]
        try:
            results = await asyncio.gather(first.translate(texts), first.translate(["Soft fill light"]))
            assert results == [["柔和补光", None, None], ["柔和补光"]]
        finally:
            await first.close()
        second = DisplayTranslations(path)
        try:
            assert await second.translate(texts) == ["柔和补光", None, None]
        finally:
            await second.close()

    asyncio.run(run())
    assert calls == [("Soft fill light", "auto", "zh-CN")]


def test_saved_vlm_prompt_is_exposed_in_result_and_legacy_canvas_image(tmp_path):
    root = tmp_path / "gen"
    image = tmp_path / "input.png"
    Image.new("RGB", (8, 8)).save(image)
    sample = SampleModel(id="one", task_type="TI2I", prompt="Analyze the lighting.",
                         negative_prompt="Do not add lights.", input_images=[str(image)])
    result_file = add_result(root, "model_a", "001", sample, "benchmark:test", config="commercial_v8_vlm_once") / "result.json"
    result = json.loads(result_file.read_text())
    result["metadata"] = {"effective_prompt": "Lift shadows on the left cheek."}
    result_file.write_text(json.dumps(result))
    catalog = ResultCatalog(root, tmp_path / "benchmarks")
    record, = catalog.records()
    assert record["generation_prompt"] == result["metadata"]["effective_prompt"]
    assert record["prompt"] == sample.prompt

    app = FastAPI()
    app.include_router(canvas_board_router(CanvasStore(tmp_path / "boards"), catalog))
    with TestClient(app) as client:
        recovered = client.get("/api/canvas/image-prompt", params={"url": record["image_urls"][0]}).json()
        assert recovered["editing_mode"] == "vlm_planned"
        assert recovered["generation_prompt"] == record["generation_prompt"]
        assert recovered["negative_prompt"] == sample.negative_prompt
        asset, = client.get("/api/canvas/assets").json()["assets"]
        assert asset["provenance"]["generation_prompt"] == record["generation_prompt"]
