import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from discord_mcp.auth_middleware import BearerTokenMiddleware


def _make_app(token):
    async def ok(request):
        return PlainTextResponse("ok")

    app = Starlette(routes=[Route("/health", ok), Route("/mcp", ok, methods=["POST"])])
    app.add_middleware(BearerTokenMiddleware, token=token)
    return app


def test_no_token_configured_allows_everything():
    client = TestClient(_make_app(token=None))
    resp = client.post("/mcp")
    assert resp.status_code == 200


def test_missing_or_wrong_bearer_rejected():
    client = TestClient(_make_app(token="secret"))
    resp = client.post("/mcp")
    assert resp.status_code == 401
    resp = client.post("/mcp", headers={"Authorization": "Bearer wrong"})
    assert resp.status_code == 401


def test_correct_bearer_accepted():
    client = TestClient(_make_app(token="secret"))
    resp = client.post("/mcp", headers={"Authorization": "Bearer secret"})
    assert resp.status_code == 200


def test_health_exempt_from_auth():
    client = TestClient(_make_app(token="secret"))
    resp = client.get("/health")
    assert resp.status_code == 200
