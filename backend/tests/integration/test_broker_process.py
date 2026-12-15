"""El proceso de MetaTrader de verdad, en un subproceso, con la librería falsa."""

import asyncio
import logging
import pickle
import sys
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.core.config import Settings, TradingMode
from app.domain.broker import Fill, Quote
from app.repositories.broker import factory
from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError, OrderRejectedError
from app.repositories.broker.mt5_client import Mt5MarketClient, Mt5TradingClient
from app.repositories.broker.mt5_market import Mt5Config
from app.repositories.broker.mt5_orders import Mt5Orders
from app.repositories.broker.mt5_process import Mt5Process
from app.repositories.broker.simulated import SimulatedTrading
from tests.fakes.metatrader import SERVER_NOW, FakeMetaTrader, Reply, make_position

TICKET = 900
READ = "copy_rates_from_pos"


class Child:
    """Un proceso de MetaTrader con la librería falsa, cuyo estado está en un archivo."""

    def __init__(self, folder: Path, *, trading: bool = True) -> None:
        self.state = folder / "estado.pickle"
        self.fake = FakeMetaTrader()
        self.fake.state_file = self.state
        self.config = Mt5Config(symbol="XAUUSD", symbols=("XAUUSD",), trading=trading, login=12345678)

    def saved(self) -> FakeMetaTrader:
        fake: FakeMetaTrader = pickle.loads(self.state.read_bytes())
        return fake

    def save(self) -> None:
        self.state.write_bytes(pickle.dumps(self.fake))

    @property
    def command(self) -> tuple[str, ...]:
        return sys.executable, "-m", "tests.fakes.child", str(self.state)

    def run[T](self, scenario: Callable[[Mt5Process], Coroutine[Any, Any, T]]) -> T:
        self.save()

        async def main() -> T:
            process = Mt5Process(self.config, self.command)
            try:
                return await asyncio.wait_for(scenario(process), timeout=30)
            finally:
                await process.shutdown()

        return asyncio.run(main())


@pytest.fixture
def child(tmp_path: Path) -> Child:
    return Child(tmp_path)


async def open_order(process: Mt5Process) -> Fill:
    return await Mt5TradingClient(process).open_by_distance("XAUUSD", "long", 0.01, 5.0, 25.0, "bot rsi M15", "app")


def kill(process: Mt5Process) -> None:
    assert process._process is not None
    process._process.kill()
    process._process.wait()


async def reading_started(marker: Path) -> None:
    while not marker.exists():
        await asyncio.sleep(0.005)


def test_answers_errors_logs_and_clean_exit(child: Child, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    child.fake.check = (10019, "No money")

    async def scenario(process: Mt5Process) -> tuple[Quote | None, int | None]:
        market = Mt5MarketClient(process)
        specs = await market.connect()
        assert specs["XAUUSD"].contract_size == 100.0
        with pytest.raises(OrderRejectedError, match="No money"):
            await open_order(process)
        with pytest.raises(RuntimeError, match="KeyError"):
            await market.bars("XAUUSD", "M2", 1)
        quote = await market.quote("XAUUSD", urgent=True)
        running = process._process
        await process.shutdown()
        assert running is not None
        return quote, running.poll()

    quote, exit_code = child.run(scenario)

    assert quote == Quote(2650.1, 2650.35, SERVER_NOW)
    assert exit_code == 0
    assert child.saved().calls[-1] == "shutdown"
    record = next(r for r in caplog.records if r.getMessage().startswith("Conectado a la cuenta"))
    assert (record.name, record.levelno) == ("app.repositories.broker.mt5_market", logging.INFO)


def test_after_shutdown_nothing_is_accepted(child: Child) -> None:
    async def scenario(process: Mt5Process) -> None:
        await process.shutdown()
        with pytest.raises(BrokerConnectionError, match="ya está cerrada"):
            await open_order(process)

    child.run(scenario)

    assert child.saved().sent == []


def test_process_that_dies_during_an_order_leaves_it_in_doubt(child: Child) -> None:
    """R1: la orden entró y la respuesta se perdió. No se repite, y el proceso siguiente la encuentra."""
    child.fake.replies = [Reply(executes=True, dies=True)]

    async def scenario(process: Mt5Process) -> Fill | None:
        await Mt5MarketClient(process).connect()
        with pytest.raises(OrderOutcomeUnknownError, match="Se perdió la respuesta"):
            await open_order(process)
        return await Mt5TradingClient(process).find_fill("XAUUSD", "long", "app", "bot rsi M15", SERVER_NOW)

    assert child.run(scenario) == Fill(5001, 2650.35, 2645.35, 2675.35, 0.01, SERVER_NOW)
    assert child.saved().calls == ["initialize", "order_send", "initialize", "shutdown"]


def test_unexpected_error_during_an_order_leaves_it_in_doubt(child: Child) -> None:
    child.fake.replies = ["no es una respuesta"]  # type: ignore[list-item]

    async def scenario(process: Mt5Process) -> None:
        with pytest.raises(OrderOutcomeUnknownError, match="AttributeError"):
            await open_order(process)

    child.run(scenario)


def test_order_after_the_process_died_is_sent_once_by_a_new_one(child: Child) -> None:
    async def scenario(process: Mt5Process) -> Fill:
        await Mt5MarketClient(process).connect()
        kill(process)
        return await open_order(process)

    assert child.run(scenario).ticket == 5001
    assert child.saved().calls == ["initialize", "initialize", "order_send", "shutdown"]


def test_order_is_not_in_doubt_if_the_new_process_cannot_connect(child: Child) -> None:
    async def scenario(process: Mt5Process) -> None:
        await Mt5MarketClient(process).connect()
        kill(process)
        child.fake.can_initialize = False
        child.save()
        with pytest.raises(BrokerConnectionError, match="No se pudo conectar"):
            await open_order(process)

    child.run(scenario)

    assert child.saved().sent == []


def test_read_lost_with_the_process_is_a_connection_error(child: Child, tmp_path: Path) -> None:
    child.fake.gate = tmp_path / "abierto"
    child.fake.waiting = tmp_path / "esperando"

    async def scenario(process: Mt5Process) -> Quote | None:
        market = Mt5MarketClient(process)
        reading = asyncio.create_task(market.bars("XAUUSD", "M15", 2))
        await reading_started(tmp_path / "esperando")
        kill(process)
        with pytest.raises(BrokerConnectionError, match="Se cerró el proceso"):
            await reading
        return await market.quote("XAUUSD")

    assert child.run(scenario) is not None


def test_orders_go_before_background_reads_and_can_be_withdrawn(child: Child, tmp_path: Path) -> None:
    child.fake.gate = tmp_path / "abierto"
    child.fake.waiting = tmp_path / "esperando"

    async def scenario(process: Mt5Process) -> None:
        market = Mt5MarketClient(process)
        running = asyncio.create_task(market.bars("XAUUSD", "M15", 1))
        await reading_started(tmp_path / "esperando")
        reads = [asyncio.create_task(market.bars("XAUUSD", "M15", 1)) for _ in range(3)]
        await asyncio.sleep(0)  # entran en la cola en este orden
        order, withdrawn = asyncio.create_task(open_order(process)), asyncio.create_task(open_order(process))
        await asyncio.sleep(0)
        withdrawn.cancel()
        await asyncio.wait([withdrawn])
        (tmp_path / "abierto").touch()
        await asyncio.gather(running, *reads, order)

    child.run(scenario)

    assert child.saved().calls == [READ, "order_send", READ, READ, READ, "shutdown"]


def test_simulated_process_cannot_send_orders_or_log_in(tmp_path: Path) -> None:
    child = Child(tmp_path, trading=False)
    child.fake.positions = [make_position(TICKET)]

    async def scenario(process: Mt5Process) -> None:
        trading = Mt5TradingClient(process)
        await Mt5MarketClient(process).connect()
        with pytest.raises(PermissionError):
            await open_order(process)
        with pytest.raises(PermissionError):
            await trading.open_at_levels("XAUUSD", "long", 0.01, 2640.0, 2670.0, "TG")
        with pytest.raises(PermissionError):
            await trading.modify_position(TICKET, 2646.0, 2668.0)
        with pytest.raises(PermissionError):
            await trading.close_position(TICKET, "cierre")
        with pytest.raises(PermissionError):
            await process.order(Mt5Orders._send, {}, "", "")

    child.run(scenario)

    saved = child.saved()
    assert (saved.sent, saved.checked, saved.initialized) == ([], [], [{}])


def test_library_that_does_not_load_is_explained(child: Child) -> None:
    async def scenario(process: Mt5Process) -> None:
        child.state.unlink()
        with pytest.raises(BrokerConnectionError, match="No se pudo cargar la librería"):
            await open_order(process)

    child.run(scenario)


def test_process_that_cannot_start_is_a_connection_error(tmp_path: Path) -> None:
    async def scenario() -> None:
        process = Mt5Process(Mt5Config(symbol="XAUUSD", symbols=("XAUUSD",)), (str(tmp_path / "no_existe.exe"),))
        with pytest.raises(BrokerConnectionError, match="No se pudo abrir"):
            await open_order(process)
        await process.shutdown()

    asyncio.run(scenario())


# ---------- Elección del broker ----------


@pytest.mark.parametrize("mode", ["simulado", "operar"])
def test_factory_follows_trading_mode(
    child: Child, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: TradingMode
) -> None:
    """Abre, modifica y cierra en cada modo. Solo en «operar» llega algo a MetaTrader."""
    child.save()
    monkeypatch.setattr(factory, "Mt5Process", lambda config: Mt5Process(config, child.command))
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    settings = Settings(
        trading_mode=mode,
        allow_real_account=False,
        symbol="XAUUSD",
        extra_symbols=(),
        data_dir=tmp_path,
        mt5_path=None,
        mt5_login=12345678,
        mt5_password=SecretStr("inventada"),
        mt5_server="Inventado-Demo",
    )

    async def scenario() -> Fill:
        market, trading = factory.create_broker(settings)
        assert isinstance(trading, SimulatedTrading) == (mode == "simulado")
        try:
            await market.connect()
            fill = await trading.open_by_distance("XAUUSD", "long", 0.02, 5.0, 25.0, "bot rsi M15", "app")
            assert await trading.modify_position(fill.ticket, 2646.0, 2670.0)
            assert await trading.close_position(fill.ticket, "TP1 parcial", 0.01)
            assert await trading.close_position(fill.ticket, "cierre")
            return fill
        finally:
            await market.shutdown()

    fill = asyncio.run(scenario())

    saved = child.saved()
    assert (fill.ticket < 0) == (mode == "simulado")
    assert len(saved.sent) == (0 if mode == "simulado" else 4)
    assert saved.initialized[0].get("login") == (None if mode == "simulado" else 12345678)
