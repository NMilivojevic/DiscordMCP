"""Regresión: `DiscordService.start()` no debe fallar por la carrera entre
`asyncio.create_task(client.start(...))` y `client.wait_until_ready()`.

discord.py sólo inicializa el `asyncio.Event` interno (`_ready`) cuando la
tarea de `client.start()` corre su primer paso; si se llama a
`wait_until_ready()` antes de eso, la librería levanta `RuntimeError`. Estos
tests reproducen ese timing con un stub, sin depender de red real.
"""

import asyncio

import pytest

from discord_mcp.discord_client import DiscordError, DiscordService


class _SlowToInitClient:
    """Stub que reproduce el timing real: `_ready` no existe hasta que la
    tarea de `start()` corre, y sólo se completa cuando "llega" el READY."""

    def __init__(self, fail: bool = False, init_delay: float = 0.03):
        self._ready = None
        self._fail = fail
        self._init_delay = init_delay
        self.user = "TestBot#0000"

    async def start(self, token):
        await asyncio.sleep(self._init_delay)  # login-like i/o
        if self._fail:
            raise RuntimeError("login failed (simulated)")
        self._ready = asyncio.Event()
        await asyncio.sleep(self._init_delay)
        self._ready.set()
        await asyncio.sleep(3600)  # se queda "corriendo" como el gateway real

    async def wait_until_ready(self):
        if self._ready is None:
            raise RuntimeError(
                "Client has not been properly initialised. "
                "Please use the login method or asynchronous context manager "
                "before calling this method"
            )
        await self._ready.wait()

    async def close(self):
        pass


@pytest.mark.asyncio
async def test_start_survives_ready_event_race():
    service = DiscordService.__new__(DiscordService)
    service.client = _SlowToInitClient()
    service._token = "fake"

    await service.start(ready_timeout=5.0)

    assert service._run_task is not None
    await service.stop()


@pytest.mark.asyncio
async def test_start_propagates_underlying_failure():
    service = DiscordService.__new__(DiscordService)
    service.client = _SlowToInitClient(fail=True)
    service._token = "fake"

    with pytest.raises(RuntimeError, match="login failed"):
        await service.start(ready_timeout=5.0)
