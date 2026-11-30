"""Proxy dataset previews to the pinned CPU renderer, independently of model workers."""
import os

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

from src.utils.paths import STATIC_ROOT


def dataset_router() -> APIRouter:
    router = APIRouter()
    base = os.environ.get('PRISM_DATASET_DEMO_URL', 'http://127.0.0.1:8777').rstrip('/')

    @router.get('/datasets', include_in_schema=False)
    def dataset_page():
        return FileResponse(STATIC_ROOT / 'dataset-demo.html')

    @router.get('/api/datasets/{resource}')
    async def dataset_resource(resource: str, request: Request):
        if resource not in {'catalog', 'scene', 'pro-scenes', 'timings', 'preview', 'asset'}:
            raise HTTPException(404, 'Unknown dataset resource')
        # First access to a supplemental collection may index all source scenes.
        timeout = httpx.Timeout(90, read=180) if resource == 'catalog' else 90
        try:
            async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
                response = await client.get(f'{base}/api/datasets/{resource}', params=request.query_params)
        except httpx.HTTPError as exc:
            raise HTTPException(503, '数据集预览服务未启动，请运行 start_prism_demo.sh') from exc
        return Response(response.content, status_code=response.status_code,
                        headers={'Content-Type': response.headers.get('content-type', 'application/octet-stream'),
                                 'Cache-Control': response.headers.get('cache-control', 'no-store')})

    return router
