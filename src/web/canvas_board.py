"""Free comparison boards: any image or text in any cell, independent row lengths."""
from pathlib import Path
from typing import Literal
from urllib.parse import quote, unquote, urlsplit

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import Field

from src.data.benchmark_loader import BenchmarkError, list_benchmarks, load_benchmark
from src.data.result_catalog import ResultCatalog, editing_mode, read_object
from src.tools.canvas_store import CanvasConflict, CanvasLayout, CanvasStore
from src.tools.display_translation import benchmark_prompt_text, result_prompt_text
from src.utils.paths import TEMPLATE_ROOT, OUTPAINTING_BENCHMARK_ROOT


class SaveBoard(CanvasLayout):
    revision: int = Field(ge=1)


def canvas_board_router(store: CanvasStore, catalog: ResultCatalog) -> APIRouter:
    router = APIRouter()

    @router.get("/canvas", include_in_schema=False)
    def page():
        return FileResponse(TEMPLATE_ROOT / "canvas-board.html")

    @router.get("/api/canvas/boards")
    def boards():
        return {"boards": store.list_boards()}

    @router.post("/api/canvas/boards", status_code=201)
    def create(payload: CanvasLayout):
        return store.create(payload)

    def operation(call):
        try:
            return call()
        except FileNotFoundError as exc:
            raise HTTPException(404, "Canvas 不存在") from exc
        except CanvasConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @router.get("/api/canvas/boards/{board_id}")
    def read(board_id: str):
        return operation(lambda: store.read(board_id))

    @router.get("/api/canvas/image-prompt")
    def image_prompt(url: str = Query(max_length=4096)):
        path = unquote(urlsplit(url).path)
        prefix = "/files/output/"
        if not path.startswith(prefix):
            return {}
        image = (catalog.output_root / path.removeprefix(prefix)).resolve()
        if not image.is_relative_to(catalog.root) or len(image.relative_to(catalog.root).parts) != 4 or not image.is_file():
            return {}
        result_path, request_path = image.with_name("result.json"), image.with_name("request.json")
        if result_path.is_symlink() or request_path.is_symlink():
            return {}
        result = read_object(result_path)
        request = read_object(request_path)
        comparison = request.get("comparison") or result.get("comparison")
        mode = editing_mode(str(result.get("config_name", "")), comparison if isinstance(comparison, dict) else {})
        return {
            **result_prompt_text(request, result),
            "editing_mode": mode or "", "negative_prompt": request.get("negative_prompt") or "",
        }

    @router.put("/api/canvas/boards/{board_id}")
    def save(board_id: str, payload: SaveBoard):
        layout = CanvasLayout.model_validate(payload.model_dump())
        return operation(lambda: store.save(board_id, layout, payload.revision))

    @router.delete("/api/canvas/boards/{board_id}")
    def delete(board_id: str, revision: int = Query(ge=1)):
        return operation(lambda: store.delete(board_id, revision))

    @router.get("/api/canvas/catalog")
    def library_catalog():
        records = catalog.records(derive_benchmark_identity=False)

        def methods_for(items):
            groups = {}
            for item in items:
                configs, runs = groups.setdefault(item["pipeline"], (set(), set()))
                configs.add(item["config_name"])
                runs.add(item["run_id"])
            return [{"pipeline": pipeline, "configs": sorted(configs), "runs": sorted(runs, reverse=True)}
                    for pipeline, (configs, runs) in sorted(groups.items())]

        datasets = {}
        for item in records:
            if item["source"].startswith("benchmark:"):
                datasets.setdefault(item["source"].removeprefix("benchmark:"), []).append(item)
        return {
            "methods": methods_for(records),
            "methods_by_benchmark": {name: methods_for(items) for name, items in datasets.items()},
            "input_methods": methods_for(item for item in records if item["reference_urls"]),
            "input_methods_by_benchmark": {
                name: methods_for(item for item in items if item["reference_urls"])
                for name, items in datasets.items()
            },
            "benchmarks": list_benchmarks(catalog.benchmark_root),
        }

    @router.get("/api/canvas/assets")
    def assets(kind: Literal["output", "input", "benchmark"] = "output", benchmark: str = "",
               pipeline: str = "", config: str = "", run: str = "", query: str = "",
               page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=60)):
        items = []
        if kind == "benchmark":
            if not benchmark:
                return {"assets": [], "total": 0, "page": 1, "pages": 1}
            try:
                samples = load_benchmark(catalog.benchmark_root, benchmark)
            except (BenchmarkError, OSError, ValueError) as exc:
                raise HTTPException(400, str(exc)) from exc
            for sample in samples:
                for index, raw in enumerate(sample.input_images):
                    path = Path(raw).resolve()
                    url = catalog._url(path)
                    if not url and path.is_relative_to(OUTPAINTING_BENCHMARK_ROOT):
                        url = "/files/outpainting-benchmark/" + quote(path.relative_to(OUTPAINTING_BENCHMARK_ROOT).as_posix())
                    if url:
                        items.append({"url": url, "caption": f"{sample.id} · 输入 {index + 1}",
                                      "provenance": {"benchmark": benchmark, "sample_id": sample.id, "role": "input", "prompt": sample.prompt, **benchmark_prompt_text(sample)}})
        else:
            for record in catalog.records(derive_benchmark_identity=False):
                if (pipeline and record["pipeline"] != pipeline) or (config and record["config_name"] != config) or (run and record["run_id"] != run):
                    continue
                if benchmark and record["source"] != f"benchmark:{benchmark}":
                    continue
                urls = record["image_urls"] if kind == "output" else record["reference_urls"]
                for index, url in enumerate(urls):
                    role = "输出" if kind == "output" else "输入"
                    items.append({"url": url, "caption": f"{record['pipeline']} / {record['config_name']} · {record['sample_id']} · {role} {index + 1}",
                                  "provenance": {**{key: str(record[key] or "") for key in (
                                      "pipeline", "config_name", "run_id", "sample_id", "result_id", "prompt", "source",
                                      "generation_prompt", "negative_prompt", "editing_mode", "prompt_zh",
                                  )}, "role": kind}})
        needle = query.strip().casefold()
        if needle:
            items = [item for item in items if needle in (item["caption"] + " " + " ".join(item["provenance"].values())).casefold()]
        pages = max(1, (len(items) + page_size - 1) // page_size)
        page = min(page, pages)
        return {"assets": items[(page - 1) * page_size:page * page_size], "total": len(items), "page": page, "pages": pages}

    return router
