"""Wrapper async sobre discord.py con las operaciones que exponemos como tools MCP."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Any

import discord

from . import attachments

logger = logging.getLogger(__name__)

# Espera entre intentos de conexión: se duplica hasta el máximo. Reintentar
# enseguida (o reiniciar el proceso) alarga los bloqueos 429 de Discord.
RETRY_INITIAL_DELAY = 60.0
RETRY_MAX_DELAY = 30 * 60.0


class DiscordError(Exception):
    """Error de uso (id inválido, canal no encontrado, permisos, etc.)."""


def _build_intents() -> discord.Intents:
    intents = discord.Intents.default()
    intents.guilds = True
    intents.guild_messages = True
    # Intents privilegiados: hay que habilitarlos en el Developer Portal (ver README).
    intents.message_content = True
    intents.members = True
    return intents


def _parse_id(raw_id: str, kind: str) -> int:
    try:
        return int(raw_id)
    except (TypeError, ValueError) as exc:
        raise DiscordError(f"{kind} inválido: {raw_id!r} no es un snowflake numérico.") from exc


class DiscordService:
    """Mantiene un `discord.Client` corriendo en background y ofrece helpers async."""

    # Motivo por el que el bot no está disponible; `None` si se puede usar.
    _unavailable: str | None = None

    def __init__(self, token: str) -> None:
        self._token = token
        self.client = self._new_client()
        self._run_task: asyncio.Task[None] | None = None

    async def start(self, ready_timeout: float = 60.0) -> None:
        self._run_task = asyncio.create_task(self.client.start(self._token))
        deadline = time.monotonic() + ready_timeout
        while True:
            if self._run_task.done():
                # Propaga el error real (p.ej. discord.LoginFailure por token inválido)
                # en vez de fallar más abajo con un RuntimeError poco claro.
                self._run_task.result()
                raise DiscordError("El proceso del bot de Discord terminó antes de quedar listo.")
            try:
                # Esperamos READY o el fin de la tarea: si el login falla mientras
                # esperamos, READY no llega nunca.
                ready = asyncio.ensure_future(self.client.wait_until_ready())
                try:
                    await asyncio.wait({ready, self._run_task}, return_when=asyncio.FIRST_COMPLETED)
                    if not ready.done():
                        continue
                    ready.result()
                finally:
                    ready.cancel()
                break
            except RuntimeError:
                # `client.start()` todavía no corrió su primer paso (no inicializó
                # el Event interno). Reintentamos hasta que lo haga.
                if time.monotonic() > deadline:
                    raise DiscordError(
                        "Tiempo de espera agotado conectando el bot de Discord."
                    ) from None
                await asyncio.sleep(0.05)
        logger.info("Bot de Discord conectado como %s", self.client.user)

    async def run_forever(self) -> None:
        """Conecta y, si falla o se cae, reintenta con espera creciente.

        Nunca deja que el error tumbe el proceso: así el servidor HTTP sigue
        arriba y el host no entra en un ciclo de reinicios.
        """
        delay = RETRY_INITIAL_DELAY
        while True:
            self._unavailable = "conectando"
            try:
                await self.start()
                self._unavailable = None
                delay = RETRY_INITIAL_DELAY
                await self._run_task
                self._unavailable = "la conexión se cerró"
            except (discord.LoginFailure, discord.PrivilegedIntentsRequired) as exc:
                # Error de configuración: reintentar no lo arregla.
                self._unavailable = f"error de configuración: {exc}"
                logger.error("Bot de Discord sin conectar, %s", self._unavailable)
                return
            except Exception as exc:
                self._unavailable = str(exc)
                logger.warning("Falló la conexión con Discord: %s", exc)
            logger.warning("Reintento de conexión con Discord en %.0f s", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, RETRY_MAX_DELAY)
            # Un cliente que falló no se puede reutilizar.
            await self.client.close()
            self.client = self._new_client()

    def _new_client(self) -> discord.Client:
        return discord.Client(intents=_build_intents())

    def _check_available(self) -> None:
        if self._unavailable is not None:
            raise DiscordError(f"El bot de Discord no está disponible ({self._unavailable}).")

    async def stop(self) -> None:
        await self.client.close()
        if self._run_task is not None:
            self._run_task.cancel()
            # Un error de la tarea ya fue registrado; no debe romper el apagado.
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._run_task

    # -- lookups -----------------------------------------------------------

    def _get_guild(self, guild_id: str) -> discord.Guild:
        self._check_available()
        gid = _parse_id(guild_id, "guild_id")
        guild = self.client.get_guild(gid)
        if guild is None:
            raise DiscordError(
                f"No se encontró el servidor {guild_id}. Verificá que el bot esté agregado a ese servidor."
            )
        return guild

    async def _get_channel(self, channel_id: str) -> discord.abc.GuildChannel | discord.Thread:
        self._check_available()
        cid = _parse_id(channel_id, "channel_id")
        channel = self.client.get_channel(cid)
        if channel is None:
            try:
                channel = await self.client.fetch_channel(cid)
            except discord.NotFound as exc:
                raise DiscordError(f"No se encontró el canal {channel_id}.") from exc
            except discord.Forbidden as exc:
                raise DiscordError(f"El bot no tiene permiso para acceder al canal {channel_id}.") from exc
        return channel  # type: ignore[return-value]

    async def _get_messageable_channel(self, channel_id: str) -> discord.abc.Messageable:
        channel = await self._get_channel(channel_id)
        if not isinstance(channel, discord.abc.Messageable):
            raise DiscordError(f"El canal {channel_id} no admite mensajes.")
        return channel

    async def _get_member(self, guild: discord.Guild, user_id: str) -> discord.Member:
        uid = _parse_id(user_id, "user_id")
        member = guild.get_member(uid)
        if member is None:
            try:
                member = await guild.fetch_member(uid)
            except discord.NotFound as exc:
                raise DiscordError(f"No se encontró el usuario {user_id} en el servidor {guild.id}.") from exc
        return member

    def _get_role(self, guild: discord.Guild, role_id: str) -> discord.Role:
        rid = _parse_id(role_id, "role_id")
        role = guild.get_role(rid)
        if role is None:
            raise DiscordError(f"No se encontró el rol {role_id} en el servidor {guild.id}.")
        return role

    # -- listado -------------------------------------------------------------

    def list_guilds(self) -> list[dict[str, Any]]:
        self._check_available()
        return [
            {"id": str(g.id), "name": g.name, "member_count": g.member_count}
            for g in self.client.guilds
        ]

    def list_channels(self, guild_id: str) -> list[dict[str, Any]]:
        guild = self._get_guild(guild_id)
        result = []
        for ch in guild.channels:
            result.append(
                {
                    "id": str(ch.id),
                    "name": ch.name,
                    "type": str(ch.type),
                    "category": ch.category.name if ch.category else None,
                }
            )
        return result

    async def list_members(self, guild_id: str, limit: int = 50) -> list[dict[str, Any]]:
        guild = self._get_guild(guild_id)
        members = []
        async for member in guild.fetch_members(limit=limit):
            members.append(
                {
                    "id": str(member.id),
                    "name": str(member),
                    "display_name": member.display_name,
                    "bot": member.bot,
                }
            )
        return members

    def list_roles(self, guild_id: str) -> list[dict[str, Any]]:
        guild = self._get_guild(guild_id)
        return [
            {"id": str(role.id), "name": role.name, "position": role.position}
            for role in guild.roles
        ]

    # -- mensajes --------------------------------------------------------

    async def send_message(self, channel_id: str, content: str) -> dict[str, Any]:
        channel = await self._get_messageable_channel(channel_id)
        message = await channel.send(content)
        return {
            "id": str(message.id),
            "channel_id": str(message.channel.id),
            "jump_url": message.jump_url,
        }

    async def read_messages(
        self, channel_id: str, limit: int = 20, before_message_id: str | None = None
    ) -> list[dict[str, Any]]:
        channel = await self._get_messageable_channel(channel_id)
        before = None
        if before_message_id is not None:
            before = discord.Object(id=_parse_id(before_message_id, "before_message_id"))
        messages = []
        async for msg in channel.history(limit=limit, before=before):
            messages.append(
                {
                    "id": str(msg.id),
                    "author": str(msg.author),
                    "author_id": str(msg.author.id),
                    "content": msg.content,
                    "timestamp": msg.created_at.isoformat(),
                    "jump_url": msg.jump_url,
                    "attachments": [
                        {
                            "id": str(a.id),
                            "filename": a.filename,
                            "content_type": a.content_type,
                            "size": a.size,
                        }
                        for a in msg.attachments
                    ],
                    "reactions": [
                        {"emoji": str(r.emoji), "count": r.count, "me": r.me}
                        for r in msg.reactions
                    ],
                }
            )
        return messages

    async def _get_own_message(self, channel_id: str, message_id: str) -> discord.Message:
        message = await self._get_message(channel_id, message_id)
        if message.author.id != self.client.user.id:
            raise DiscordError("Sólo se pueden editar o borrar mensajes enviados por el bot.")
        return message

    async def edit_message(self, channel_id: str, message_id: str, content: str) -> dict[str, Any]:
        if not content.strip():
            raise DiscordError("El contenido no puede estar vacío.")
        message = await self._get_own_message(channel_id, message_id)
        edited = await message.edit(content=content)
        return {
            "id": str(edited.id),
            "channel_id": str(edited.channel.id),
            "jump_url": edited.jump_url,
        }

    async def delete_message(self, channel_id: str, message_id: str) -> dict[str, Any]:
        message = await self._get_own_message(channel_id, message_id)
        await message.delete()
        return {"ok": True, "deleted_message_id": str(message.id)}

    # -- adjuntos ------------------------------------------------------------

    async def _get_message(self, channel_id: str, message_id: str) -> discord.Message:
        channel = await self._get_messageable_channel(channel_id)
        mid = _parse_id(message_id, "message_id")
        try:
            return await channel.fetch_message(mid)
        except discord.NotFound as exc:
            raise DiscordError(f"No se encontró el mensaje {message_id}.") from exc

    async def read_attachment(
        self, channel_id: str, message_id: str, attachment_id: str, first_page: int = 1
    ) -> list[str | bytes]:
        message = await self._get_message(channel_id, message_id)
        aid = _parse_id(attachment_id, "attachment_id")
        attachment = next((a for a in message.attachments if a.id == aid), None)
        if attachment is None:
            raise DiscordError(f"El mensaje {message_id} no tiene el adjunto {attachment_id}.")
        if attachment.size > attachments.MAX_DOWNLOAD_BYTES:
            raise DiscordError("El adjunto supera los 20 MB.")
        data = await attachment.read()
        try:
            return await asyncio.to_thread(attachments.render, data, first_page)
        except ValueError as exc:
            raise DiscordError(str(exc)) from exc

    async def copy_attachments(
        self, source_channel_id: str, message_id: str, target_channel_id: str, content: str = ""
    ) -> dict[str, Any]:
        message = await self._get_message(source_channel_id, message_id)
        if not message.attachments:
            raise DiscordError(f"El mensaje {message_id} no tiene adjuntos.")
        target = await self._get_messageable_channel(target_channel_id)
        files = [await a.to_file() for a in message.attachments]
        sent = await target.send(content or None, files=files)
        return {
            "id": str(sent.id),
            "channel_id": str(sent.channel.id),
            "jump_url": sent.jump_url,
        }

    # -- hilos y reacciones -------------------------------------------------

    async def create_thread(
        self,
        channel_id: str,
        name: str,
        message_id: str | None = None,
        auto_archive_minutes: int = 1440,
    ) -> dict[str, Any]:
        channel = await self._get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            raise DiscordError("Sólo se pueden crear hilos en canales de texto.")
        if message_id is not None:
            mid = _parse_id(message_id, "message_id")
            message = await channel.fetch_message(mid)
            thread = await message.create_thread(
                name=name, auto_archive_duration=auto_archive_minutes
            )
        else:
            thread = await channel.create_thread(
                name=name,
                auto_archive_duration=auto_archive_minutes,
                type=discord.ChannelType.public_thread,
            )
        return {"id": str(thread.id), "name": thread.name, "jump_url": thread.jump_url}

    async def add_reaction(self, channel_id: str, message_id: str, emoji: str) -> dict[str, Any]:
        channel = await self._get_messageable_channel(channel_id)
        mid = _parse_id(message_id, "message_id")
        message = await channel.fetch_message(mid)
        await message.add_reaction(emoji)
        return {"ok": True}

    async def remove_reaction(self, channel_id: str, message_id: str, emoji: str) -> dict[str, Any]:
        channel = await self._get_messageable_channel(channel_id)
        mid = _parse_id(message_id, "message_id")
        message = await channel.fetch_message(mid)
        await message.remove_reaction(emoji, self.client.user)
        return {"ok": True}

    # -- roles -------------------------------------------------------------

    async def add_role_to_member(self, guild_id: str, user_id: str, role_id: str) -> dict[str, Any]:
        guild = self._get_guild(guild_id)
        member = await self._get_member(guild, user_id)
        role = self._get_role(guild, role_id)
        await member.add_roles(role, reason="Solicitado vía Discord MCP")
        return {"ok": True}

    async def remove_role_from_member(
        self, guild_id: str, user_id: str, role_id: str
    ) -> dict[str, Any]:
        guild = self._get_guild(guild_id)
        member = await self._get_member(guild, user_id)
        role = self._get_role(guild, role_id)
        await member.remove_roles(role, reason="Solicitado vía Discord MCP")
        return {"ok": True}
