"""Arranque y cierre de verdad, con un puerto del equipo y los servicios falsos."""

import asyncio
import contextlib
import logging
import signal as signals
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

import pytest
import uvicorn
from httpx import AsyncClient
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

from app import main
from app.assembly import Services, running
from app.core.config import BACKEND_DIR, Settings
from app.repositories.broker.errors import BrokerConnectionError
from tests.characterization.page_cases import MAIN, _set_series
from tests.characterization.service_cases import signal
from tests.fakes.page import ServicePage, make_settings
from tests.integration.test_api_orders import ACCEPT, names, until


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    return make_settings(tmp_path).model_copy(update={"port": port, "host": "127.0.0.1"})


def no_connection(_: Settings) -> AbstractAsyncContextManager[Services]:
    raise BrokerConnectionError("No se pudo conectar con MetaTrader 5: sin terminal")


@pytest.fixture(autouse=True)
def _restore_uvicorn_log() -> Iterator[None]:
    yield
    logging.getLogger("uvicorn.error").setLevel(logging.NOTSET)


def test_without_metatrader_it_says_so_and_exits(settings: Settings, caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(SystemExit) as stopped:
        main.serve(settings, no_connection)
    assert stopped.value.code
    messages = [record.getMessage() for record in caplog.records if record.levelno >= logging.ERROR]
    assert messages[0] == "No se pudo conectar con MetaTrader 5: sin terminal"
    assert messages[1].startswith("Abre MetaTrader 5")
    assert len(messages) == 2  # sin la traza


def test_a_second_program_does_not_start(settings: Settings, caplog: pytest.LogCaptureFixture) -> None:
    """Ni siquiera conecta con MetaTrader: operaría las mismas señales."""

    def start(_: Settings) -> AbstractAsyncContextManager[Services]:
        pytest.fail("No debía arrancar")

    with socket.create_server((settings.host, settings.port)), pytest.raises(SystemExit) as stopped:
        main.serve(settings, start)
    assert stopped.value.code == 1
    assert "¿Está ya abierto el programa?" in caplog.text


def test_opening_it_to_the_network_is_warned(settings: Settings, caplog: pytest.LogCaptureFixture) -> None:
    with pytest.raises(SystemExit):
        main.serve(settings.model_copy(update={"host": "0.0.0.0"}), no_connection)
    assert "La página no tiene contraseña" in caplog.text


def test_closing_with_open_pages_and_an_order_in_progress(settings: Settings, tmp_path: Path) -> None:
    """Las páginas no retrasan el cierre, y la orden a medias queda registrada antes de soltar la conexión."""
    page = ServicePage(tmp_path)
    page.set_signals(MAIN, [signal(1)])
    _set_series(page.broker, m5=60)
    events: list[str] = []

    @asynccontextmanager
    async def start(_: Settings) -> AsyncIterator[Services]:
        async with running(page.services):
            yield page.services
        events.append("servicios cerrados")

    async def scenario() -> float:
        page.broker.gate = asyncio.Event()
        url, own = f"127.0.0.1:{settings.port}", main.page_url(settings)
        config = uvicorn.Config(
            main.create_app(settings, start), lifespan="on", log_level="warning", timeout_graceful_shutdown=1
        )
        server = uvicorn.Server(config)
        listener = main.reserve_port(settings)
        serving = asyncio.create_task(server.serve(sockets=[listener]))
        await until(lambda: server.started)
        with pytest.raises(InvalidStatus) as rejected:
            await connect(f"ws://{url}/ws", origin="http://web-ajena.example")  # type: ignore[arg-type]
        assert rejected.value.response.status_code == 403

        async with (
            AsyncClient(base_url=own, headers={"origin": own}) as client,
            connect(f"ws://{url}/ws", origin=own) as open_page,  # type: ignore[arg-type]
        ):
            assert '"type":"history"' in str(await asyncio.wait_for(open_page.recv(), 3))
            order = asyncio.create_task(client.post(ACCEPT))
            await until(lambda: bool(page.broker.orders))
            started = time.perf_counter()
            server.should_exit = True
            with contextlib.suppress(ConnectionClosed):
                while True:
                    await asyncio.wait_for(open_page.recv(), 3)
            await asyncio.sleep(1.2)  # ya pasó lo que espera uvicorn, pero la orden no ha contestado
            assert events == []
            assert not serving.done()
            page.broker.gate.set()
            await asyncio.wait_for(serving, 3)
            order.cancel()
            await asyncio.gather(order, return_exceptions=True)
        return time.perf_counter() - started

    assert asyncio.run(scenario()) < 4
    assert events == ["servicios cerrados"]
    (opened,) = page.services.books[MAIN].executed()
    assert (opened.status, names(page)) == ("accepted", ["open"])


DEMO = """
import signal, sys, tempfile
from tests import demo
signal.signal(signal.SIGBREAK, signal.default_int_handler)  # a otro proceso no se le puede enviar Ctrl+C
tempfile.tempdir = sys.argv.pop()
demo.main()
assert "MetaTrader5" not in sys.modules
"""


@pytest.mark.skipif(sys.platform != "win32", reason="Ctrl+C se envía de otra forma")
def test_the_demo_starts_and_closes(settings: Settings, tmp_path: Path) -> None:
    """Al cerrarla con Ctrl+C no deja nada en el disco."""
    own = main.page_url(settings)
    process = subprocess.Popen(
        [sys.executable, "-c", DEMO, str(settings.port), str(tmp_path)],
        cwd=BACKEND_DIR,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        stderr=subprocess.PIPE,
        text=True,
    )

    async def ask() -> None:
        async with AsyncClient(base_url=own) as client, asyncio.timeout(30):
            while True:
                with contextlib.suppress(OSError):
                    async with connect(f"{own.replace('http', 'ws')}/ws", origin=own) as page:  # type: ignore[arg-type]
                        assert '"mode":"simulado"' in str(await page.recv())
                        break
                await asyncio.sleep(0.2)
            assert (await client.get("/api/history")).json()["rows"]

    try:
        asyncio.run(ask())
        process.send_signal(signals.CTRL_BREAK_EVENT)
        _, errors = process.communicate(timeout=15)
    finally:
        process.kill()
    assert (process.returncode, "Traceback" in errors) == (0, False)
    assert list(tmp_path.iterdir()) == []
