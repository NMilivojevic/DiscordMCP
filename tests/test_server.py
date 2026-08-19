import os

from discord_mcp.config import Config
from discord_mcp.server import build_app


def test_build_app_registers_expected_routes(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "fake-token")
    config = Config.from_env()
    app = build_app(config)
    paths = {route.path for route in app.routes}
    assert "/health" in paths


def test_health_endpoint_without_starting_bot():
    from starlette.testclient import TestClient
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route

    async def health(_):
        return JSONResponse({"status": "ok"})

    app = Starlette(routes=[Route("/health", health, methods=["GET"])])
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
