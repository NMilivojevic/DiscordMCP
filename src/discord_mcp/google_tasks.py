"""Cliente mínimo de la API de Google Tasks (OAuth con refresh token)."""

from __future__ import annotations

import time
from datetime import date
from typing import Any
from urllib.parse import quote

import httpx

TOKEN_URL = "https://oauth2.googleapis.com/token"
API_URL = "https://tasks.googleapis.com/tasks/v1"


class GoogleTasksError(RuntimeError):
    pass


def _seg(value: str) -> str:
    """Escapa un id para usarlo como un único segmento de la URL."""
    if value in ("", ".", ".."):
        raise GoogleTasksError(f"Id inválido: {value!r}")
    return quote(value, safe="@")


def _due(value: str) -> str:
    # La API sólo guarda la fecha; la hora se descarta.
    return f"{date.fromisoformat(value).isoformat()}T00:00:00.000Z"


def _task(item: dict) -> dict:
    keys = ("id", "title", "notes", "status", "due", "completed", "parent")
    return {key: item[key] for key in keys if key in item}


class GoogleTasksService:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._credentials = {
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        self._http = httpx.AsyncClient(timeout=20, transport=transport)
        self._access_token: str | None = None
        self._expires_at = 0.0

    async def _token(self) -> str:
        if self._access_token and time.monotonic() < self._expires_at:
            return self._access_token
        response = await self._http.post(TOKEN_URL, data=self._credentials)
        if response.is_error:
            raise GoogleTasksError(
                f"Google rechazó el refresh token ({response.status_code}). Generá uno nuevo."
            )
        data = response.json()
        self._access_token = data["access_token"]
        self._expires_at = time.monotonic() + data.get("expires_in", 3600) - 60
        return self._access_token

    async def _request(self, method: str, path: str, **kwargs: Any) -> dict:
        headers = {"Authorization": f"Bearer {await self._token()}"}
        response = await self._http.request(method, API_URL + path, headers=headers, **kwargs)
        if response.is_error:
            raise GoogleTasksError(f"Google Tasks {response.status_code}: {response.text[:300]}")
        return response.json() if response.content else {}

    async def _all_items(self, path: str, params: dict) -> list[dict]:
        items: list[dict] = []
        while True:
            data = await self._request("GET", path, params=params)
            items.extend(data.get("items", []))
            if not data.get("nextPageToken"):
                return items
            params = {**params, "pageToken": data["nextPageToken"]}

    async def list_task_lists(self) -> list[dict]:
        items = await self._all_items("/users/@me/lists", {"maxResults": 100})
        return [{"id": i["id"], "title": i.get("title", "")} for i in items]

    async def list_tasks(self, list_id: str = "@default", show_completed: bool = False) -> list[dict]:
        flag = "true" if show_completed else "false"
        params = {"maxResults": 100, "showCompleted": flag, "showHidden": flag}
        items = await self._all_items(f"/lists/{_seg(list_id)}/tasks", params)
        return [_task(i) for i in items]

    async def create_task(
        self, title: str, list_id: str = "@default", notes: str | None = None, due: str | None = None
    ) -> dict:
        body = {"title": title}
        if notes is not None:
            body["notes"] = notes
        if due:
            body["due"] = _due(due)
        return _task(await self._request("POST", f"/lists/{_seg(list_id)}/tasks", json=body))

    async def update_task(
        self,
        task_id: str,
        list_id: str = "@default",
        title: str | None = None,
        notes: str | None = None,
        due: str | None = None,
        completed: bool | None = None,
    ) -> dict:
        body: dict[str, Any] = {}
        if title is not None:
            body["title"] = title
        if notes is not None:
            body["notes"] = notes
        if due is not None:
            body["due"] = _due(due) if due else None
        if completed is not None:
            body["status"] = "completed" if completed else "needsAction"
            if not completed:
                body["completed"] = None
        if not body:
            raise GoogleTasksError("No hay nada para actualizar.")
        path = f"/lists/{_seg(list_id)}/tasks/{_seg(task_id)}"
        return _task(await self._request("PATCH", path, json=body))

    async def delete_task(self, task_id: str, list_id: str = "@default") -> dict:
        await self._request("DELETE", f"/lists/{_seg(list_id)}/tasks/{_seg(task_id)}")
        return {"deleted": task_id}

    async def close(self) -> None:
        await self._http.aclose()


def register_tools(mcp: Any, service: GoogleTasksService) -> None:
    @mcp.tool()
    async def google_tasks_list_lists() -> list[dict]:
        """Lista las listas de Google Tasks."""
        return await service.list_task_lists()

    @mcp.tool()
    async def google_tasks_list(list_id: str = "@default", show_completed: bool = False) -> list[dict]:
        """Lista las tareas de una lista de Google Tasks."""
        return await service.list_tasks(list_id, show_completed)

    @mcp.tool()
    async def google_tasks_create(
        title: str, list_id: str = "@default", notes: str | None = None, due: str | None = None
    ) -> dict:
        """Crea una tarea. `due` es YYYY-MM-DD (Google Tasks no guarda la hora)."""
        return await service.create_task(title, list_id, notes, due)

    @mcp.tool()
    async def google_tasks_update(
        task_id: str,
        list_id: str = "@default",
        title: str | None = None,
        notes: str | None = None,
        due: str | None = None,
        completed: bool | None = None,
    ) -> dict:
        """Edita una tarea o la marca como completada. `due` vacío quita la fecha."""
        return await service.update_task(task_id, list_id, title, notes, due, completed)

    @mcp.tool()
    async def google_tasks_delete(task_id: str, list_id: str = "@default") -> dict:
        """Borra de forma permanente una tarea."""
        return await service.delete_task(task_id, list_id)
