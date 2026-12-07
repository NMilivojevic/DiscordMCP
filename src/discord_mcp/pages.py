"""Páginas públicas que Google pide para publicar la app OAuth."""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import HTMLResponse
from starlette.routing import Route

_HEAD = '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'

HOME = _HEAD + """<title>nevena-tasks</title>
<h1>nevena-tasks</h1>
<p>A personal, self-hosted connector that lets its owner view, create, edit,
complete and delete their own Google Tasks from an AI assistant (Claude).
It is not offered to the public.</p>
<p><a href="/privacy">Privacy policy</a></p>
"""

PRIVACY = _HEAD + """<title>nevena-tasks: privacy policy</title>
<h1>Privacy policy</h1>
<p>nevena-tasks is for the personal use of its owner only.</p>
<ul>
<li><b>Data accessed:</b> the owner's Google Tasks and task lists.</li>
<li><b>Use:</b> only to carry out the owner's requests.</li>
<li><b>Sharing:</b> task data requested by the owner is sent to the owner's AI
assistant (Claude, by Anthropic) and handled under that service's terms. It is
not sold or used for advertising.</li>
<li><b>Storage:</b> the server does not store task data. OAuth credentials are
kept in the hosting provider's environment settings.</li>
<li><b>Removal:</b> access can be revoked at any time at
<a href="https://myaccount.google.com/permissions">myaccount.google.com/permissions</a>.</li>
<li><b>Contact:</b> through the
<a href="https://github.com/NMilivojevic/DiscordMCP">project repository</a>.</li>
</ul>
<p><a href="/">Home</a></p>
"""


async def _home(_: Request) -> HTMLResponse:
    return HTMLResponse(HOME)


async def _privacy(_: Request) -> HTMLResponse:
    return HTMLResponse(PRIVACY)


routes = [
    Route("/", _home, methods=["GET"]),
    Route("/privacy", _privacy, methods=["GET"]),
]
