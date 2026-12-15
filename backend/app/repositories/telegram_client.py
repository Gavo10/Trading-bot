"""Conexión con Telegram (Telethon): escucha los canales de señales con la cuenta del usuario.

La sesión se crea una vez con `scripts/telegram_login.py` y da acceso a la cuenta: está en la carpeta de datos, fuera de
git. Aquí solo se lee.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Collection, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from app.domain.models import ChannelMessage
from app.domain.telegram_channels import normalize

log = logging.getLogger(__name__)
logging.getLogger("telethon").setLevel(logging.WARNING)

RETRY_SECONDS = 15.0
LONG_RETRY_SECONDS = 60.0  # cuando hace falta que el usuario haga algo

_LOGIN = "ejecuta scripts/telegram_login.py"


@dataclass(frozen=True, slots=True)
class TelegramStatus:
    """`unconfigured`: faltan los datos de la API; `no_session`: falta iniciar sesión. `channels`: los que se
    escuchan."""

    status: Literal["starting", "unconfigured", "no_session", "error", "connected"]
    message: str
    channels: tuple[str, ...] = ()


class MessageSource(Protocol):
    """De dónde llegan los mensajes de los canales."""

    @property
    def status(self) -> TelegramStatus: ...

    async def run(self, on_message: Callable[[ChannelMessage], Awaitable[None]]) -> None:
        """Entrega los mensajes nuevos y editados hasta que se cancele. Si se corta la conexión, la repite."""


@dataclass(frozen=True, slots=True)
class TelegramCredentials:
    api_id: int
    api_hash: str


class _NotReadyError(Exception):
    """No se puede escuchar hasta que el usuario haga algo."""

    def __init__(self, status: TelegramStatus, retry: float = LONG_RETRY_SECONDS) -> None:
        super().__init__(status.message)
        self.status, self.retry = status, retry


class TelethonSource:
    """`create_client`: crea el cliente de Telethon a partir de la sesión guardada; se cambia en las pruebas."""

    def __init__(
        self,
        credentials: TelegramCredentials | None,
        channels: Collection[str],
        session: Path,
        create_client: Callable[[TelegramCredentials, Path], Any] | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.status = TelegramStatus("starting", "Conectando con Telegram…")
        self._credentials, self._names, self._session = credentials, channels, session
        self._create_client, self._sleep = create_client or _client_in_memory, sleep

    def _set(self, status: TelegramStatus) -> None:
        if status != self.status:
            log.info("Telegram: %s", status.message)
        self.status = status

    async def run(self, on_message: Callable[[ChannelMessage], Awaitable[None]]) -> None:
        if self._credentials is None:
            self._set(TelegramStatus("unconfigured", "Faltan TELEGRAM_API_ID y TELEGRAM_API_HASH en backend/.env"))
            return
        while True:
            retry = RETRY_SECONDS
            try:
                await self._listen(self._credentials, on_message)
                self._set(TelegramStatus("error", "Se cortó la conexión con Telegram. Reintentando…"))
            except _NotReadyError as error:
                self._set(error.status)
                retry = error.retry
            except Exception as error:  # red, Telegram caído, sesión dañada...
                log.exception("Error en la conexión con Telegram")
                self._set(TelegramStatus("error", f"Error con Telegram ({type(error).__name__}). Reintentando…"))
            await self._sleep(retry)

    async def _listen(
        self, credentials: TelegramCredentials, on_message: Callable[[ChannelMessage], Awaitable[None]]
    ) -> None:
        """Conecta y entrega mensajes hasta que se corte la conexión."""
        if not self._session.exists():
            raise _NotReadyError(TelegramStatus("no_session", f"Falta iniciar sesión: {_LOGIN}"), RETRY_SECONDS)
        client = self._create_client(credentials, self._session)
        try:
            await client.connect()
            if not await client.is_user_authorized():
                raise _NotReadyError(TelegramStatus("no_session", f"La sesión de Telegram caducó: {_LOGIN}"))
            channels = await find_channels(client, self._names)
            if not channels:
                message = "No encontré ninguno de los canales en tu Telegram (revisa TELEGRAM_CHANNELS)"
                raise _NotReadyError(TelegramStatus("error", message))
            _subscribe(client, channels, on_message)
            self._set(_connected(self._names, channels))
            await client.run_until_disconnected()
        finally:
            await _disconnect(client)


def _connected(names: Iterable[str], channels: dict[int, str]) -> TelegramStatus:
    text = f"Conectado · escuchando {len(channels)} canal{'es' if len(channels) != 1 else ''}"
    if missing := missing_channels(names, channels.values()):
        text += f" (no encontré: {', '.join(missing)})"
    return TelegramStatus("connected", text, tuple(sorted(channels.values())))


def _subscribe(client: Any, channels: dict[int, str], on_message: Callable[[ChannelMessage], Awaitable[None]]) -> None:
    from telethon import events

    async def handle(event: Any) -> None:
        message, channel = event.message, channels.get(event.chat_id, str(event.chat_id))
        try:
            await on_message(
                ChannelMessage(event.chat_id, channel, message.id, message.message or "", message.date.timestamp())
            )
        except Exception:
            log.exception("Error al procesar un mensaje de %s", channel)

    for event_type in (events.NewMessage, events.MessageEdited):
        client.add_event_handler(handle, event_type(chats=list(channels)))


async def _disconnect(client: Any) -> None:
    try:
        await client.disconnect()
    except Exception as error:
        log.warning("Telegram: error al desconectar: %s", error)


def _client_in_memory(credentials: TelegramCredentials, session: Path) -> Any:
    """Con la sesión copiada a memoria: Telethon guarda en ella cada chat que ve pasar, y así no escribe en el disco ni
    bloquea el archivo."""
    from telethon import TelegramClient
    from telethon.sessions import SQLiteSession, StringSession

    disk = SQLiteSession(str(session))
    try:
        memory = StringSession(StringSession.save(disk))
    finally:
        disk.close()
    return TelegramClient(memory, credentials.api_id, credentials.api_hash)


# ---------- Canales ----------


async def find_channels(client: Any, names: Iterable[str]) -> dict[int, str]:
    """{id: título} de los canales y grupos de la cuenta cuyo nombre empieza por alguno de `names`."""
    wanted = tuple(filter(None, map(normalize, names)))  # uno vacío valdría para cualquier chat
    return {
        dialog.id: dialog.name
        async for dialog in client.iter_dialogs()
        if (dialog.is_channel or dialog.is_group) and normalize(dialog.name or "").startswith(wanted)
    }


def missing_channels(names: Iterable[str], found: Iterable[str]) -> list[str]:
    titles = [normalize(title) for title in found]
    return [name for name in names if not any(title.startswith(normalize(name)) for title in titles)]
