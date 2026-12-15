"""Conexión con Telegram, con un cliente de Telethon falso."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable, Coroutine
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr

import telegram_login
from app.assembly import create_source, data_paths
from app.domain.models import ChannelMessage
from app.repositories.telegram_client import TelegramCredentials, TelethonSource, missing_channels
from app.repositories.telegram_messages import load_messages
from tests.fakes.page import make_settings

POSTED = datetime(2026, 1, 14, 12, tzinfo=UTC)
CHANNELS = {1: "FX KINGS - PULSE 🥇", 2: "Otro canal", 3: "FX Kings - ASIA"}


def event(text: str | None, chat: int = 1, number: int = 7) -> Any:
    return SimpleNamespace(chat_id=chat, message=SimpleNamespace(id=number, message=text, date=POSTED))


class FakeClient:
    """`script`: lo que pasa mientras está conectado; al acabar, se corta la conexión."""

    def __init__(
        self,
        script: Callable[["FakeClient"], Coroutine[Any, Any, None]] | None = None,
        *,
        authorized: bool = True,
        channels: dict[int, str] | None = None,
        failure: Exception | None = None,
    ) -> None:
        self._script, self._authorized, self._failure = script, authorized, failure
        self._channels = CHANNELS if channels is None else channels
        self.handlers: list[tuple[Callable[[Any], Coroutine[Any, Any, None]], Any]] = []
        self.calls: list[str] = []

    async def connect(self) -> None:
        self.calls.append("connect")
        if self._failure:
            raise self._failure

    start = connect

    async def is_user_authorized(self) -> bool:
        return self._authorized

    async def iter_dialogs(self) -> AsyncIterator[Any]:
        for chat_id, title in self._channels.items():
            yield SimpleNamespace(id=chat_id, name=title, is_channel=chat_id != 3, is_group=chat_id == 3)
        yield SimpleNamespace(id=9, name="FX KINGS - PULSE", is_channel=False, is_group=False)  # una persona

    async def iter_messages(self, chat_id: int, limit: int) -> AsyncIterator[Any]:
        for number, text in enumerate(("señal", None)):
            yield SimpleNamespace(id=chat_id * 10 + number, date=POSTED, edit_date=POSTED, message=text)

    def add_event_handler(self, handler: Any, event_type: Any) -> None:
        self.handlers.append((handler, event_type))

    async def run_until_disconnected(self) -> None:
        if self._script:
            await self._script(self)

    async def disconnect(self) -> None:
        self.calls.append("disconnect")


class StopError(BaseException):
    """Acaba la prueba cuando el adaptador ya no tiene más clientes."""


async def listen(
    folder: Path,
    clients: list[FakeClient],
    on_message: Callable[[ChannelMessage], Coroutine[Any, Any, None]] | None = None,
    names: tuple[str, ...] = ("FX KINGS - PULSE", "FX KINGS - ASIA", "FX KINGS - LONDRES"),
) -> tuple[list[ChannelMessage], list[tuple[str, str]], list[float], TelethonSource]:
    """Mensajes recibidos, estado antes de cada reintento y lo que se espera hasta él."""
    (folder / "prueba.session").touch()
    received: list[ChannelMessage] = []
    statuses: list[tuple[str, str]] = []
    waits: list[float] = []
    queue = list(clients)

    async def keep(message: ChannelMessage) -> None:
        received.append(message)

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        statuses.append((source.status.status, source.status.message))
        if not queue:
            raise StopError

    credentials = TelegramCredentials(1, "inventado")
    source = TelethonSource(credentials, names, folder / "prueba.session", lambda *_: queue.pop(0), sleep)
    with pytest.raises(StopError):
        await source.run(on_message or keep)
    return received, statuses, waits, source


def test_new_and_edited_messages_are_delivered(tmp_path: Path) -> None:
    during = []

    async def script(client: FakeClient) -> None:
        for number, (handler, _) in enumerate(client.handlers):
            await handler(event(f"texto {number}", chat=1 + 2 * number))
        await client.handlers[0][0](event(None))
        during.append([event_type.chats for _, event_type in client.handlers])

    client = FakeClient(script)
    received, statuses, waits, _ = asyncio.run(listen(tmp_path, [client]))
    assert [(m.chat_id, m.channel, m.msg_id, m.text, m.posted) for m in received] == [
        (1, CHANNELS[1], 7, "texto 0", POSTED.timestamp()),
        (3, CHANNELS[3], 7, "texto 1", POSTED.timestamp()),
        (1, CHANNELS[1], 7, "", POSTED.timestamp()),
    ]
    assert during == [[[1, 3], [1, 3]]]  # solo los canales elegidos
    assert [type(event_type).__name__ for _, event_type in client.handlers] == ["NewMessage", "MessageEdited"]
    assert (statuses[0][0], waits, client.calls) == ("error", [15.0], ["connect", "disconnect"])


def test_it_reconnects_after_a_cut_or_an_error(tmp_path: Path) -> None:
    async def script(client: FakeClient) -> None:
        await client.handlers[0][0](event("tras el corte"))

    clients = [FakeClient(), FakeClient(failure=ConnectionError("red")), FakeClient(script)]
    received, statuses, waits, _ = asyncio.run(listen(tmp_path, clients))
    assert [m.text for m in received] == ["tras el corte"]
    assert waits == [15.0] * 3
    assert "ConnectionError" in statuses[1][1]
    assert all(client.calls[-1] == "disconnect" for client in clients)


def test_an_error_in_a_message_does_not_cut_the_connection(tmp_path: Path) -> None:
    texts = []

    async def fail(message: ChannelMessage) -> None:
        texts.append(message.text)
        raise RuntimeError("fallo")

    async def script(client: FakeClient) -> None:
        for text in "ab":
            await client.handlers[0][0](event(text))

    asyncio.run(listen(tmp_path, [FakeClient(script)], fail))
    assert texts == ["a", "b"]


def test_status_names_missing_channels(tmp_path: Path) -> None:
    seen: list[Any] = []

    async def scenario() -> None:
        source: TelethonSource | None = None

        async def script(_: FakeClient) -> None:
            assert source is not None
            seen.append(source.status)
            raise StopError

        (tmp_path / "s.session").touch()
        source = TelethonSource(
            TelegramCredentials(1, "x"),
            ("FX KINGS - PULSE", "FX KINGS - LONDRES"),
            tmp_path / "s.session",
            lambda *_: FakeClient(script),
        )
        with pytest.raises(StopError):
            await source.run(lambda _: asyncio.sleep(0))

    asyncio.run(scenario())
    assert (seen[0].status, seen[0].channels) == ("connected", (CHANNELS[1],))
    assert seen[0].message == "Conectado · escuchando 1 canal (no encontré: FX KINGS - LONDRES)"


@pytest.mark.parametrize(
    ("client", "status", "wait"),
    [
        (FakeClient(authorized=False), "no_session", 60.0),
        (FakeClient(channels={}), "error", 60.0),
    ],
)
def test_what_the_user_has_to_fix_is_retried_slowly(
    tmp_path: Path, client: FakeClient, status: str, wait: float
) -> None:
    _, statuses, waits, _ = asyncio.run(listen(tmp_path, [client]))
    assert (statuses[0][0], waits, client.calls[-1]) == (status, [wait], "disconnect")


def test_an_empty_name_does_not_match_every_chat(tmp_path: Path) -> None:
    client = FakeClient()
    _, statuses, _, _ = asyncio.run(listen(tmp_path, [client], names=("", "FX KINGS - LONDRES")))
    assert statuses[0][0] == "error"
    assert client.handlers == []


def test_without_credentials_or_session_it_never_connects(tmp_path: Path) -> None:
    async def scenario() -> None:
        source = create_source(make_settings(tmp_path))
        await source.run(lambda _: asyncio.sleep(0))
        assert source.status.status == "unconfigured"

        def create(*_: Any) -> Any:
            raise AssertionError("no debe conectar")

        async def sleep(_: float) -> None:
            raise StopError

        waiting = TelethonSource(TelegramCredentials(1, "x"), ("a",), tmp_path / "no.session", create, sleep)
        with pytest.raises(StopError):
            await waiting.run(lambda _: asyncio.sleep(0))
        assert waiting.status.status == "no_session"

    asyncio.run(scenario())


def test_the_hash_is_never_shown(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    settings = make_settings(tmp_path).model_copy(update={"telegram_api_hash": SecretStr("hash-secreto")})
    with caplog.at_level(logging.DEBUG):
        create_source(settings)
    assert "hash-secreto" not in f"{settings!r} {settings.model_dump_json()} {caplog.text}"


def test_session_belongs_to_this_project_and_is_shared_by_both_modes(tmp_path: Path) -> None:
    paths = {data_paths(make_settings(tmp_path, mode)).telegram_session for mode in _MODES}
    assert paths == {tmp_path / "tradebot_telegram.session"}


_MODES: Any = ("simulado", "operar")


def test_login_saves_the_messages_the_backtest_reads(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    client = FakeClient()
    settings = make_settings(tmp_path).model_copy(update={"telegram_channels": ("FX KINGS", "FX KINGS - GOLD SCALPER")})
    asyncio.run(telegram_login.login(client, settings))
    path = tmp_path / "registros" / "telegram_mensajes.json"
    assert [m["id"] for m in json.loads(path.read_text(encoding="utf-8"))] == [10, 30]
    assert [m["canal"] for m in load_messages(path)] == [CHANNELS[1], CHANNELS[3]]
    assert "FX KINGS - GOLD SCALPER" in capsys.readouterr().out  # el que falta
    assert client.calls == ["connect", "disconnect"]


def test_login_needs_the_api_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(telegram_login, "get_settings", lambda: make_settings(tmp_path))
    assert telegram_login.main() == 1
    assert "Faltan" in capsys.readouterr().out


def test_missing_channels_ignore_case_and_emojis() -> None:
    assert missing_channels(("fx kings - pulse", "FX KINGS - X"), CHANNELS.values()) == ["FX KINGS - X"]
