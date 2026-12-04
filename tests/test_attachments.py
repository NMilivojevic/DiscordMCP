import io

import pypdfium2 as pdfium
import pytest
from PIL import Image

from discord_mcp import attachments
from discord_mcp.discord_client import DiscordError, DiscordService
from discord_mcp.server import _build_mcp_server


def _png(size=(4000, 3000)) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", size, "red").save(out, format="PNG")
    return out.getvalue()


def _pdf(pages: int) -> bytes:
    pdf = pdfium.PdfDocument.new()
    for _ in range(pages):
        pdf.new_page(595, 842)
    out = io.BytesIO()
    pdf.save(out)
    return out.getvalue()


def test_image_is_downscaled_to_jpeg():
    [jpeg] = attachments.render(_png())
    assert Image.open(io.BytesIO(jpeg)).size == (2000, 1500)


def test_pdf_is_paginated():
    data = _pdf(7)
    first = attachments.render(data)
    assert first[0] == "PDF: páginas 1-5 de 7."
    assert sum(isinstance(p, bytes) for p in first) == 5
    assert attachments.render(data, 6)[0] == "PDF: páginas 6-7 de 7."
    with pytest.raises(ValueError):
        attachments.render(data, 8)


def test_text_and_unsupported():
    assert attachments.render("čćž".encode()) == ["čćž"]
    with pytest.raises(ValueError):
        attachments.render(b"\xff\xfe\x00\x81")


class _Attachment:
    id = 5
    size = 100

    async def read(self):
        return _png((10, 10))


class _Message:
    attachments = [_Attachment()]


def _service() -> DiscordService:
    service = DiscordService.__new__(DiscordService)

    async def get_message(channel_id, message_id):
        return _Message()

    service._get_message = get_message
    return service


async def test_tool_returns_image_content():
    mcp = _build_mcp_server(_service())
    result = await mcp.call_tool(
        "read_attachment", {"channel_id": "1", "message_id": "2", "attachment_id": "5"}
    )
    content = getattr(result, "content", result)
    assert [c.type for c in content] == ["image"]


async def test_unknown_attachment_raises():
    with pytest.raises(DiscordError):
        await _service().read_attachment("1", "2", "999")


async def test_copy_attachments_reuploads_files():
    sent = {}

    class _File:
        async def to_file(self):
            return "archivo"

    class _Source:
        attachments = [_File()]

    class _Target:
        async def send(self, content, files):
            sent.update(content=content, files=files)
            message = type("M", (), {"id": 9, "jump_url": "u"})()
            message.channel = type("C", (), {"id": 3})()
            return message

    service = _service()

    async def get_message(channel_id, message_id):
        return _Source()

    async def get_channel(channel_id):
        return _Target()

    service._get_message = get_message
    service._get_messageable_channel = get_channel
    result = await service.copy_attachments("1", "2", "3")
    assert result == {"id": "9", "channel_id": "3", "jump_url": "u"}
    assert sent == {"content": None, "files": ["archivo"]}
