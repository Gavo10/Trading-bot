"""Cliente de la aplicación sin abrir puertos: peticiones HTTP y la conexión en vivo de una página."""

import asyncio
import json
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.assembly import Services
from app.core.config import Settings
from app.main import create_app

HOST = "127.0.0.1:8010"
ORIGIN = f"http://{HOST}"


def browser(app: FastAPI, headers: Mapping[str, str] | None = None) -> AsyncClient:
    """Como la propia página, salvo que se den otras cabeceras. Un error inesperado es una respuesta 500."""
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    return AsyncClient(transport=transport, base_url=ORIGIN, headers={"origin": ORIGIN} if headers is None else headers)


@asynccontextmanager
async def serving(services: Services, settings: Settings) -> AsyncIterator[FastAPI]:
    """La aplicación abierta con esos servicios, sin sus bucles de fondo."""

    @asynccontextmanager
    async def start(_: Settings) -> AsyncIterator[Services]:
        yield services

    app = create_app(settings, start)
    async with app.router.lifespan_context(app):
        yield app


class PageSocket:
    """Conexión en vivo de una página. Con `reading` cerrado, la página no recoge lo que se le envía."""

    def __init__(self, app: FastAPI, query: str = "", headers: Mapping[str, str] | None = None) -> None:
        values = {"host": HOST, "origin": ORIGIN} if headers is None else headers
        self._app = app
        self._scope: dict[str, Any] = {
            **{"type": "websocket", "path": "/ws", "raw_path": b"/ws", "root_path": "", "scheme": "ws"},
            **{"query_string": query.encode(), "subprotocols": []},
            "headers": [(name.encode(), value.encode()) for name, value in values.items()],
        }
        self._incoming: asyncio.Queue[Any] = asyncio.Queue()
        self._sent: asyncio.Queue[Any] = asyncio.Queue()
        self.reading = asyncio.Event()
        self.reading.set()
        self.task: asyncio.Task[None]
        self.answer: dict[str, Any] = {}

    async def _send(self, message: Any) -> None:
        await self.reading.wait()
        self._sent.put_nowait(message)

    async def __aenter__(self) -> "PageSocket":
        self._incoming.put_nowait({"type": "websocket.connect"})
        self.task = asyncio.create_task(self._app(self._scope, self._incoming.get, self._send))
        self.answer = await self._event()
        return self

    async def __aexit__(self, *_: object) -> None:
        self.leave()
        await asyncio.wait([self.task], timeout=1)
        self.task.cancel()

    def leave(self) -> None:
        self._incoming.put_nowait({"type": "websocket.disconnect", "code": 1001})

    async def _event(self, seconds: float = 2) -> dict[str, Any]:
        event: dict[str, Any] = await asyncio.wait_for(self._sent.get(), seconds)
        return event

    async def waiting(self, seconds: float = 0.05) -> list[dict[str, Any]]:
        """Los mensajes que lleguen hasta que pase ese tiempo sin ninguno."""
        found = []
        while True:
            try:
                found.append(json.loads((await self._event(seconds))["text"]))
            except TimeoutError:
                return found
