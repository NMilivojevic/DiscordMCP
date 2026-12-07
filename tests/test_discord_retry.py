"""Si Discord rechaza el login (p.ej. 429), se reintenta con espera creciente."""

import asyncio

import discord
import pytest

from discord_mcp import discord_client
from discord_mcp.discord_client import DiscordError, DiscordService


class _Client:
    def __init__(self, error=None):
        self._error = error
        self._ready = asyncio.Event()
        self.user = "TestBot#0000"
        self.guilds = []

    async def start(self, token):
        await asyncio.sleep(0)
        if self._error:
            raise self._error
        self._ready.set()
        await asyncio.Event().wait()

    async def wait_until_ready(self):
        await self._ready.wait()

    async def close(self):
        pass


def _service(clients):
    service = DiscordService.__new__(DiscordService)
    service._token = "fake"
    service._run_task = None
    remaining = iter(clients)
    service._new_client = lambda: next(remaining)
    service.client = service._new_client()
    return service


def _record_sleeps(monkeypatch):
    delays = []
    real_sleep = asyncio.sleep

    async def fake_sleep(seconds):
        if seconds >= 1:
            delays.append(seconds)
        await real_sleep(0)

    monkeypatch.setattr(discord_client.asyncio, "sleep", fake_sleep)
    return delays, real_sleep


async def test_retries_with_growing_delay_until_connected(monkeypatch):
    delays, real_sleep = _record_sleeps(monkeypatch)
    failures = [_Client(RuntimeError("429 Too Many Requests")) for _ in range(7)]
    service = _service([*failures, _Client()])

    task = asyncio.create_task(service.run_forever())
    for _ in range(500):
        await real_sleep(0)

    assert delays == [60, 120, 240, 480, 960, 1800, 1800]
    assert service.list_guilds() == []
    task.cancel()
    await service.stop()


async def test_bad_token_is_not_retried(monkeypatch):
    delays, _ = _record_sleeps(monkeypatch)
    service = _service([_Client(discord.LoginFailure("bad token"))])

    await asyncio.wait_for(service.run_forever(), 2)

    assert delays == []
    with pytest.raises(DiscordError, match="no está disponible"):
        service.list_guilds()
