from dataclasses import dataclass

import pytest

from discord_mcp.discord_client import DiscordError, DiscordService, _parse_id


def test_parse_id_accepts_numeric_string():
    assert _parse_id("123456789", "guild_id") == 123456789


def test_parse_id_rejects_non_numeric():
    with pytest.raises(DiscordError):
        _parse_id("not-a-snowflake", "guild_id")


@dataclass
class _FakeGuild:
    id: int
    name: str
    member_count: int


class _FakeClient:
    def __init__(self, guilds):
        self.guilds = guilds


def test_list_guilds_serializes_ids_as_strings():
    service = DiscordService.__new__(DiscordService)  # skip discord.Client construction
    service.client = _FakeClient([_FakeGuild(id=42, name="Test", member_count=3)])
    result = service.list_guilds()
    assert result == [{"id": "42", "name": "Test", "member_count": 3}]


def test_get_guild_raises_when_not_found():
    service = DiscordService.__new__(DiscordService)

    class _Client:
        def get_guild(self, gid):
            return None

    service.client = _Client()
    with pytest.raises(DiscordError):
        service._get_guild("999")
