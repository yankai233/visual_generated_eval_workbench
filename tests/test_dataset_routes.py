from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.web.datasets import dataset_router


def test_dataset_html_and_unrecognized_resource():
    app = FastAPI()
    app.include_router(dataset_router())
    with TestClient(app) as client:
        response = client.get('/datasets')
        assert response.status_code == 200
        assert 'PrismLayers 数据集实验室' in response.text
        assert client.get('/api/datasets/config.json').status_code == 404


def test_proxy_keeps_preview_query_and_http_failure(monkeypatch):
    import httpx

    seen = []

    async def get(self, url, params):
        seen.append((url, dict(params)))
        return httpx.Response(422, content=b'blocked layer', headers={'content-type':'text/plain'})

    monkeypatch.setattr(httpx.AsyncClient, 'get', get)
    app = FastAPI()
    app.include_router(dataset_router())
    with TestClient(app) as client:
        response = client.get('/api/datasets/preview', params={
            'uid':'PrismLayersReal/case_830/move_01_00', 'kind':'target', 'mode':'canvas_only'})
        assert response.status_code == 422
        assert response.content == b'blocked layer'
        assert seen[0][1]['uid'] == 'PrismLayersReal/case_830/move_01_00'


def test_unavailable_renderer_is_clear_503(monkeypatch):
    import httpx

    async def get(self, *args, **kwargs):
        raise httpx.ConnectError('unavailable')

    monkeypatch.setattr(httpx.AsyncClient, 'get', get)
    app = FastAPI()
    app.include_router(dataset_router())
    with TestClient(app) as client:
        response = client.get('/api/datasets/catalog')
        assert response.status_code == 503
        assert 'start_prism_demo.sh' in response.json()['detail']
