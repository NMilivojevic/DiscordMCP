"""Middleware ASGI para proteger el servidor con un token estático.

Claude.ai permite configurar un header fijo (p. ej. `Authorization: Bearer <token>`)
en el diálogo "Add custom connector" -> "Request headers", sin necesidad de un
flujo OAuth completo. Este middleware valida ese header en cada request.
"""

from __future__ import annotations

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

# Rutas públicas: health checks y las páginas que pide Google OAuth.
_EXEMPT_PATHS = {"/health", "/healthz", "/", "/privacy"}


class BearerTokenMiddleware:
    def __init__(self, app: ASGIApp, token: str | None) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or not self.token
            or scope.get("path") in _EXEMPT_PATHS
            or scope.get("method") == "OPTIONS"
        ):
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        header = request.headers.get("authorization", "")
        expected = f"Bearer {self.token}"
        if header != expected:
            response = JSONResponse({"error": "unauthorized"}, status_code=401)
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)
