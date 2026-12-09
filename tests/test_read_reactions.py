from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from discord_mcp.discord_client import DiscordService


class _History:
    def __init__(self, messages):
        self._messages = messages

    def __aiter__(self):
        async def gen():
            for m in self._messages:
                yield m

        return gen()


class _Channel:
    def __init__(self, messages):
        self._messages = messages

    def history(self, limit, before):
        return _History(self._messages)


def _message(reactions):
    return SimpleNamespace(
        id=1,
        author=SimpleNamespace(id=2, __str__=lambda self: "bot#1"),
        content="hola",
        created_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
        jump_url="https://discord.com/channels/1/2/1",
        attachments=[],
        reactions=reactions,
    )


def _service(messages):
    service = DiscordService.__new__(DiscordService)  # skip discord.Client construction

    async def _get_channel(channel_id):
        return _Channel(messages)

    service._get_messageable_channel = _get_channel
    return service


@pytest.mark.asyncio
async def test_read_messages_includes_reactions():
    reactions = [
        SimpleNamespace(emoji="1️⃣", count=2, me=True),
        SimpleNamespace(emoji="2️⃣", count=1, me=False),
    ]
    result = await _service([_message(reactions)]).read_messages("10")
    assert result[0]["reactions"] == [
        {"emoji": "1️⃣", "count": 2, "me": True},
        {"emoji": "2️⃣", "count": 1, "me": False},
    ]


@pytest.mark.asyncio
async def test_read_messages_without_reactions_returns_empty_list():
    result = await _service([_message([])]).read_messages("10")
    assert result[0]["reactions"] == []
