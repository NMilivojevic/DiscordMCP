import json

import httpx
import pytest

from discord_mcp.config import Config
from discord_mcp.google_tasks import GoogleTasksError, GoogleTasksService
from discord_mcp.server import build_app
from starlette.testclient import TestClient


def make_service(handler):
    def route(request):
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "abc", "expires_in": 3600})
        return handler(request)

    return GoogleTasksService("id", "secret", "refresh", transport=httpx.MockTransport(route))


async def test_list_tasks_follows_pages():
    def handler(request):
        assert request.headers["authorization"] == "Bearer abc"
        if "pageToken" in request.url.params:
            return httpx.Response(200, json={"items": [{"id": "2", "title": "b"}]})
        return httpx.Response(200, json={"items": [{"id": "1", "title": "a"}], "nextPageToken": "n"})

    assert [t["id"] for t in await make_service(handler).list_tasks()] == ["1", "2"]


async def test_create_and_complete():
    seen = []

    def handler(request):
        seen.append((request.method, json.loads(request.content)))
        return httpx.Response(200, json={"id": "1", "title": "x"})

    service = make_service(handler)
    await service.create_task("x", due="2026-12-09")
    await service.update_task("1", completed=True)
    assert seen == [
        ("POST", {"title": "x", "due": "2026-12-09T00:00:00.000Z"}),
        ("PATCH", {"status": "completed"}),
    ]


async def test_rejects_bad_id_and_empty_update():
    service = make_service(lambda request: httpx.Response(204))
    with pytest.raises(GoogleTasksError):
        await service.delete_task("..")
    with pytest.raises(GoogleTasksError):
        await service.update_task("1")


def test_google_requires_auth_token(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "d")
    monkeypatch.delenv("MCP_AUTH_TOKEN", raising=False)
    for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"):
        monkeypatch.setenv(name, "v")
    with pytest.raises(RuntimeError):
        Config.from_env()
    monkeypatch.setenv("MCP_AUTH_TOKEN", "t")
    config = Config.from_env()
    assert config.google_tasks == ("v", "v", "v")
    assert build_app(config) is not None


def test_pages_are_public_but_mcp_is_not():
    config = Config("d", "t", "0.0.0.0", 8000, "/mcp")
    client = TestClient(build_app(config))  # sin lifespan: no conecta a Discord
    assert client.get("/").status_code == 200
    assert "Privacy policy" in client.get("/privacy").text
    assert client.post("/mcp", json={}).status_code == 401
