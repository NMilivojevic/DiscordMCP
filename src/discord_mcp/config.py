"""Carga de configuración desde variables de entorno."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _split_csv(value: str | None) -> list[str]:
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class Config:
    discord_token: str
    mcp_auth_token: str | None
    host: str
    port: int
    streamable_http_path: str
    allowed_hosts: list[str] = field(default_factory=list)
    allowed_origins: list[str] = field(default_factory=list)
    # (client_id, client_secret, refresh_token); None desactiva Google Tasks.
    google_tasks: tuple[str, str, str] | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls) -> "Config":
        token = os.environ.get("DISCORD_BOT_TOKEN")
        if not token:
            raise RuntimeError(
                "Falta la variable de entorno DISCORD_BOT_TOKEN con el token del bot de Discord."
            )
        google = tuple(
            os.environ.get(name, "").strip()
            for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN")
        )
        if any(google) and not all(google):
            raise RuntimeError(
                "Google Tasks necesita GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET y GOOGLE_REFRESH_TOKEN."
            )
        if all(google) and not os.environ.get("MCP_AUTH_TOKEN"):
            raise RuntimeError("Google Tasks requiere MCP_AUTH_TOKEN para proteger el servidor.")
        return cls(
            google_tasks=google if all(google) else None,
            discord_token=token,
            mcp_auth_token=os.environ.get("MCP_AUTH_TOKEN") or None,
            host=os.environ.get("HOST", "0.0.0.0"),
            port=int(os.environ.get("PORT", "8000")),
            streamable_http_path=os.environ.get("MCP_STREAMABLE_HTTP_PATH", "/mcp"),
            allowed_hosts=_split_csv(os.environ.get("ALLOWED_HOSTS")),
            allowed_origins=_split_csv(os.environ.get("ALLOWED_ORIGINS")),
        )
