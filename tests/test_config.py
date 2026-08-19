import pytest

from discord_mcp.config import Config


def test_from_env_requires_token(monkeypatch):
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    with pytest.raises(RuntimeError):
        Config.from_env()


def test_from_env_defaults(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "abc")
    monkeypatch.delenv("MCP_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    config = Config.from_env()
    assert config.discord_token == "abc"
    assert config.mcp_auth_token is None
    assert config.host == "0.0.0.0"
    assert config.port == 8000
    assert config.streamable_http_path == "/mcp"
    assert config.allowed_hosts == []
    assert config.allowed_origins == []


def test_from_env_parses_csv_lists(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "abc")
    monkeypatch.setenv("ALLOWED_HOSTS", "example.com, api.example.com")
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://claude.ai")
    config = Config.from_env()
    assert config.allowed_hosts == ["example.com", "api.example.com"]
    assert config.allowed_origins == ["https://claude.ai"]
