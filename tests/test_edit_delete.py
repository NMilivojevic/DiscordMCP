from types import SimpleNamespace

import pytest

from discord_mcp.discord_client import DiscordError, DiscordService
from discord_mcp.server import _build_mcp_server

BOT_ID = 1


class _Message:
    id = 10
    jump_url = "url"
    channel = SimpleNamespace(id=20)

    def __init__(self, author_id):
        self.author = SimpleNamespace(id=author_id)
        self.content = "viejo"
        self.deleted = False

    async def edit(self, content):
        self.content = content
        return self

    async def delete(self):
        self.deleted = True


def _service(message) -> DiscordService:
    service = DiscordService.__new__(DiscordService)
    service.client = SimpleNamespace(user=SimpleNamespace(id=BOT_ID))

    async def get_message(channel_id, message_id):
        return message

    service._get_message = get_message
    return service


async def test_edit_and_delete_own_message():
    message = _Message(BOT_ID)
    service = _service(message)
    await service.edit_message("20", "10", "nuevo")
    assert message.content == "nuevo"
    await service.delete_message("20", "10")
    assert message.deleted


async def test_other_authors_messages_are_protected():
    message = _Message(2)
    service = _service(message)
    with pytest.raises(DiscordError):
        await service.edit_message("20", "10", "nuevo")
    with pytest.raises(DiscordError):
        await service.delete_message("20", "10")
    assert message.content == "viejo" and not message.deleted


async def test_tools_are_registered():
    names = {t.name for t in await _build_mcp_server(_service(None)).list_tools()}
    assert {"edit_message", "delete_message"} <= names
