"""Construye el servidor MCP (Streamable HTTP) con las tools de Discord."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from mcp.server import MCPServer
from mcp.server.mcpserver import Image
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route

from .auth_middleware import BearerTokenMiddleware
from .config import Config
from .discord_client import DiscordService
from .google_tasks import GoogleTasksService, register_tools
from .pages import routes as page_routes

logger = logging.getLogger(__name__)


def _build_mcp_server(discord_service: DiscordService) -> MCPServer:
    mcp = MCPServer(
        "discord-mcp",
        title="Discord",
        instructions=(
            "Herramientas para leer y enviar mensajes de Discord, listar servidores/canales/"
            "miembros, crear hilos, reaccionar a mensajes y gestionar roles. Los ids de "
            "servidores, canales, mensajes, usuarios y roles son snowflakes de Discord "
            "(números en formato string)."
        ),
    )

    @mcp.tool()
    def list_guilds() -> list[dict]:
        """Lista los servidores (guilds) de Discord a los que el bot tiene acceso."""
        return discord_service.list_guilds()

    @mcp.tool()
    def list_channels(guild_id: str) -> list[dict]:
        """Lista los canales de un servidor de Discord dado su guild_id."""
        return discord_service.list_channels(guild_id)

    @mcp.tool()
    async def list_members(guild_id: str, limit: int = 50) -> list[dict]:
        """Lista miembros de un servidor de Discord (hasta `limit`, por defecto 50)."""
        return await discord_service.list_members(guild_id, limit=limit)

    @mcp.tool()
    def list_roles(guild_id: str) -> list[dict]:
        """Lista los roles de un servidor de Discord."""
        return discord_service.list_roles(guild_id)

    @mcp.tool()
    async def send_message(channel_id: str, content: str) -> dict:
        """Envía un mensaje de texto a un canal o hilo de Discord."""
        return await discord_service.send_message(channel_id, content)

    @mcp.tool()
    async def edit_message(channel_id: str, message_id: str, content: str) -> dict:
        """Reemplaza el texto de un mensaje enviado por el bot (los adjuntos se conservan)."""
        return await discord_service.edit_message(channel_id, message_id, content)

    @mcp.tool()
    async def delete_message(channel_id: str, message_id: str) -> dict:
        """Borra de forma permanente un mensaje enviado por el bot."""
        return await discord_service.delete_message(channel_id, message_id)

    @mcp.tool()
    async def read_messages(
        channel_id: str, limit: int = 20, before_message_id: str | None = None
    ) -> list[dict]:
        """Lee los últimos mensajes de un canal o hilo (más reciente primero).

        Usá `before_message_id` para paginar hacia atrás en el historial.
        """
        return await discord_service.read_messages(
            channel_id, limit=limit, before_message_id=before_message_id
        )

    @mcp.tool(structured_output=False)
    async def read_attachment(
        channel_id: str, message_id: str, attachment_id: str, first_page: int = 1
    ) -> list:
        """Abre un adjunto (imagen, PDF o texto) y devuelve su contenido.

        Los ids de adjuntos salen de `read_messages`. En PDFs devuelve hasta 5
        páginas por llamada a partir de `first_page`.
        """
        parts = await discord_service.read_attachment(
            channel_id, message_id, attachment_id, first_page=first_page
        )
        return [Image(data=p, format="jpeg") if isinstance(p, bytes) else p for p in parts]

    @mcp.tool()
    async def copy_attachments(
        source_channel_id: str, message_id: str, target_channel_id: str, content: str = ""
    ) -> dict:
        """Copia los archivos adjuntos de un mensaje a otro canal o hilo, con texto opcional."""
        return await discord_service.copy_attachments(
            source_channel_id, message_id, target_channel_id, content=content
        )

    @mcp.tool()
    async def create_thread(
        channel_id: str,
        name: str,
        message_id: str | None = None,
        auto_archive_minutes: int = 1440,
    ) -> dict:
        """Crea un hilo en un canal de texto.

        Si se pasa `message_id`, el hilo se crea a partir de ese mensaje; si no,
        se crea un hilo público nuevo sin mensaje asociado.
        """
        return await discord_service.create_thread(
            channel_id, name, message_id=message_id, auto_archive_minutes=auto_archive_minutes
        )

    @mcp.tool()
    async def add_reaction(channel_id: str, message_id: str, emoji: str) -> dict:
        """Agrega una reacción (emoji unicode o `nombre:id` de emoji custom) a un mensaje."""
        return await discord_service.add_reaction(channel_id, message_id, emoji)

    @mcp.tool()
    async def remove_reaction(channel_id: str, message_id: str, emoji: str) -> dict:
        """Quita la reacción del bot a un mensaje."""
        return await discord_service.remove_reaction(channel_id, message_id, emoji)

    @mcp.tool()
    async def add_role_to_member(guild_id: str, user_id: str, role_id: str) -> dict:
        """Asigna un rol a un miembro del servidor."""
        return await discord_service.add_role_to_member(guild_id, user_id, role_id)

    @mcp.tool()
    async def remove_role_from_member(guild_id: str, user_id: str, role_id: str) -> dict:
        """Quita un rol a un miembro del servidor."""
        return await discord_service.remove_role_from_member(guild_id, user_id, role_id)

    return mcp


def build_app(config: Config) -> Starlette:
    discord_service = DiscordService(config.discord_token)
    mcp = _build_mcp_server(discord_service)
    tasks_service = None
    if config.google_tasks:
        tasks_service = GoogleTasksService(*config.google_tasks)
        register_tools(mcp, tasks_service)

    transport_security = None
    if config.allowed_hosts or config.allowed_origins:
        transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=config.allowed_hosts,
            allowed_origins=config.allowed_origins,
        )

    mcp_asgi_app = mcp.streamable_http_app(
        streamable_http_path=config.streamable_http_path,
        transport_security=transport_security,
        host=config.host,
    )

    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        # En background: un fallo de Discord no impide que arranque el servidor.
        discord_task = asyncio.create_task(discord_service.run_forever())
        try:
            async with mcp.session_manager.run():
                yield
        finally:
            discord_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await discord_task
            await discord_service.stop()
            if tasks_service:
                await tasks_service.close()

    app = Starlette(
        routes=[
            Route("/health", health, methods=["GET"]),
            *page_routes,
            Mount("/", app=mcp_asgi_app),
        ],
        # Orden importa: Starlette envuelve la app en el orden de esta lista
        # (el primer elemento queda más "afuera"). CORS va afuera de todo para
        # que también decore las respuestas 401 del middleware de auth.
        middleware=[
            Middleware(
                CORSMiddleware,
                allow_origins=config.allowed_origins or ["*"],
                allow_methods=["GET", "POST", "DELETE"],
                allow_headers=[
                    "Authorization",
                    "Content-Type",
                    "Last-Event-ID",
                    "Mcp-Protocol-Version",
                    "Mcp-Session-Id",
                ],
                expose_headers=["Mcp-Session-Id"],
            ),
            Middleware(BearerTokenMiddleware, token=config.mcp_auth_token),
        ],
        lifespan=lifespan,
    )
    return app
