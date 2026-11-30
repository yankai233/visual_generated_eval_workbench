from __future__ import annotations

import hashlib
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal
from urllib.parse import unquote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from PIL import Image, ImageOps
from pydantic import BaseModel, Field

from src.data.result_catalog import ResultCatalog
from src.matrix.store import evaluation_catalog, evaluation_results
from src.pipelines.registry import discover_pipelines
from src.utils.paths import TEMPLATE_ROOT


THUMBNAIL_SIZE = (384, 384)
IMAGE_SUFFIXES = {".png", ".jpeg", ".jpg", ".webp", ".bmp", ".gif", ".tiff", ".tif"}
EditingMode = Literal["direct_prompt", "vlm_planned"]


class ComparisonColumn(BaseModel):
    pipeline: str = Field(min_length=1, max_length=128)
    editing_mode: EditingMode | None = None
    config_name: str | None = None
    run_id: str | None = None


class ComparisonView(BaseModel):
    source: str
    subset_group: str = Field(default="", max_length=256)
    subset: str = Field(default="", max_length=256)
    prompt_version: int | None = Field(default=None, ge=1, le=9999)
    editing_mode: EditingMode | None = None
    columns: list[ComparisonColumn] = Field(min_length=1, max_length=16)
    sample_ids: list[str] = Field(default_factory=list, max_length=10000)
    query: str = Field(default="", max_length=1000)
    only_common: bool = False
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=50)


class ComparisonGroup(BaseModel):
    result_ids: list[str] = Field(min_length=1, max_length=500)
    name: str | None = Field(default=None, max_length=120)


def comparison_router(catalog: ResultCatalog) -> APIRouter:
    router = APIRouter()

    @router.get("/compare", include_in_schema=False)
    async def page() -> FileResponse:
        return FileResponse(TEMPLATE_ROOT / "compare.html")

    @router.get("/api/comparison/catalog")
    def index() -> dict:
        payload = catalog.catalog()
        payload["pipeline_labels"] = {
            name: cls.display_name or name for name, cls in discover_pipelines().items()
        }
        return payload

    @router.get("/api/comparison/samples")
    def samples(source: str, subset_group: str = "", subset: str = "",
                prompt_version: int | None = Query(default=None, ge=1, le=9999),
                editing_mode: EditingMode | None = None) -> dict:
        return {"samples": catalog.samples(source, subset_group, subset, version=prompt_version, mode=editing_mode)}

    @router.get("/api/comparison/records")
    def records(source: str = "users") -> dict:
        return {"records": catalog.records(source)}

    @router.get("/api/comparison/evaluation/catalog")
    def metric_catalog() -> dict:
        return {"tasks": evaluation_catalog()}

    @router.get("/api/comparison/evaluation/results")
    def metric_results(task: str, benchmark: str) -> dict:
        try:
            return evaluation_results(catalog.output_root / "matrix", task, benchmark)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/comparison/view")
    def view(payload: ComparisonView) -> dict:
        return catalog.view(payload.model_dump())

    @router.get("/api/comparison/thumbnail")
    def thumbnail(request: Request, url: str = Query(max_length=4096)) -> Response:
        for prefix, root in (("/files/output/", catalog.output_root), ("/files/benchmarks/", catalog.benchmark_root)):
            if url.startswith(prefix):
                source = (root / unquote(url.removeprefix(prefix))).resolve()
                if source.is_relative_to(root) and source.suffix.lower() in IMAGE_SUFFIXES and source.is_file():
                    break
        else:
            raise HTTPException(404, "找不到图片")

        try:
            modified = source.stat()
        except OSError as exc:
            raise HTTPException(404, "找不到图片") from exc
        key = hashlib.sha256(f"webp-{THUMBNAIL_SIZE}-{source}-{modified.st_size}-{modified.st_mtime_ns}".encode()).hexdigest()
        etag = f'"{key}"'
        headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)

        cached = catalog.root / ".comparison" / "thumbnails" / f"{key}.webp"
        if not cached.is_file():
            temporary: Path | None = None
            try:
                with Image.open(source) as image:
                    # Preserve transparency and use the same orientation as the original preview.
                    image = ImageOps.exif_transpose(image)
                    image.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
                    cached.parent.mkdir(parents=True, exist_ok=True)
                    with NamedTemporaryFile(dir=cached.parent, delete=False) as handle:
                        temporary = Path(handle.name)
                        image.save(handle, format="WEBP", quality=80)
                    os.replace(temporary, cached)
            except (OSError, ValueError, Image.DecompressionBombError) as exc:
                raise HTTPException(404, "无法读取预览图") from exc
            finally:
                if temporary is not None:
                    temporary.unlink(missing_ok=True)
        return FileResponse(cached, media_type="image/webp", headers=headers)

    @router.post("/api/comparison/group")
    def group(payload: ComparisonGroup) -> dict:
        try:
            catalog.set_group(payload.result_ids, payload.name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True}

    return router
