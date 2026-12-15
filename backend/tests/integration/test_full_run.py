"""El programa entero, con el broker simulado y una fuente de mercado falsa: de la señal al historial, con reinicio."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

import pytest

from app import assembly
from app.domain.broker import Quote
from app.domain.models import Bar, ChannelMessage, Signal
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.factory import Broker
from app.repositories.broker.simulated import SimulatedTrading
from tests.characterization.candles import M15, MARKETS, history, resample
from tests.characterization.page_cases import MAIN, PULSE, key
from tests.characterization.service_cases import backtest_result
from tests.fakes.broker import FakeBroker
from tests.fakes.market import GOLD
from tests.fakes.page import FakeSource, ServicePage, make_settings

LATER = 1040 * 7 * 86400  # las velas se ponen en el futuro: así su día es siempre el último del resultado por día
SIGNAL_TIME = 1_775_223_000 + LATER  # vela de M15 con un pullback alcista en el historial inventado


class Run:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.market = FakeBroker()
        self.page: ServicePage
        self._bars = [Bar(**candle | {"time": candle["time"] + LATER}) for candle in resample(history(MARKETS[0]), M15)]
        self.restart()

    def restart(self) -> None:
        trading = SimulatedTrading(self.market, self.folder / "simulado" / "simulado.json")
        clock = self.page.clock if hasattr(self, "page") else None
        self.page = ServicePage(self.folder, mode="simulado", market=self.market, trading=trading)
        if clock:
            self.page.clock.now = clock.now
        backtests = cast(Any, self.page.services.backtests)
        backtests._results = {MAIN: {("pullback", "M15"): backtest_result("rentable")}}

    def show_bars(self, forming: int) -> None:
        """Velas hasta la que se forma a esa hora, con el precio en su apertura."""
        self.market.series["M15"] = [bar for bar in self._bars if bar.time <= forming][-600:]
        price = self.market.series["M15"][-1].open
        self.market.now = Quote(price, round(price + 0.2, 2), forming)

    async def cycle(self, bid: float | None = None) -> None:
        if bid is not None:
            self.market.price(bid, seconds=3)
        self.page.clock.now += 6
        await self.page.services.cycle.review(self.page.services.feed._page._scanners[MAIN])
        await self.page.cycle()

    @property
    def signal(self) -> Signal:
        (signal,) = self.page.services.books[MAIN].executed()
        return signal


def test_from_the_signal_to_the_history(tmp_path: Path) -> None:
    async def scenario() -> None:
        run = Run(tmp_path)
        run.page.services.agents.set_enabled("auto", True)
        run.show_bars(SIGNAL_TIME)
        await run.cycle()
        run.page.clock.now += 1
        run.show_bars(SIGNAL_TIME + M15)  # se cierra la vela de la señal
        await run.cycle()
        opened = run.signal
        assert (opened.setup, opened.agent, opened.status, opened.lot) == ("pullback", "auto", "accepted", 0.03)
        assert opened.ticket is not None
        assert opened.ticket < 0
        assert opened.tps is not None

        await run.cycle(opened.tps[0] + 0.05)
        run.restart()
        assert (run.signal.stage, run.signal.ticket) == (1, opened.ticket)
        await run.cycle(opened.tps[1] + 0.05)
        status = await run.page.services.orders._trading.position_status(opened.ticket)
        assert (run.signal.stage, getattr(status, "volume", None)) == (2, 0.01)  # dos parciales de 0,01

        await run.cycle(opened.tps[0] - 1)  # vuelve hasta el SL, que ya está en TP1
        closed = run.signal
        assert closed.status == "archived"
        assert closed.pnl is not None
        assert closed.pnl > 0

        price = run.market.now.ask
        text = f"GOLD BUY ZONE {price:.2f}\nSL {price - 8:.2f}\nTP1 {price + 4:.2f}\nTP2 {price + 9:.2f}"
        await run.page.message(1, text)
        await run.page.message(1, text)
        await run.cycle(price + 4.5)
        run.restart()
        await run.cycle(price + 9.5)
        trade = run.page.telegram.get(key(1))
        assert (trade.status, trade.outcome, trade.stage) == ("closed", "won", 2)

        rows = (await run.page.services.history.read()).rows
        assert [(row.trade.position, row.strategy and row.strategy.key, row.detail) for row in rows] == [
            (trade.ticket, "PULSE", PULSE.removeprefix("FX KINGS - ")),
            (opened.ticket, "pullback", "Pullback en tendencia · M15"),
        ]
        assert [row.trade.profit for row in rows] == [trade.pnl, closed.pnl]
        report = await run.page.services.daily.refresh()
        assert report is not None
        assert sum(totals.profit for _, totals in report.operated) == pytest.approx(closed.pnl)
        assert sum(day.profit for day in report.account["all"]) == pytest.approx(trade.pnl + closed.pnl)

        assert run.market.orders == []  # a MetaTrader no llega ninguna orden
        assert [path.name for path in tmp_path.iterdir()] == ["simulado"]

    asyncio.run(scenario())


def test_operating_data_is_not_touched_in_simulated_mode(tmp_path: Path) -> None:
    async def scenario() -> None:
        real = ServicePage(tmp_path)
        await real.message(1, "GOLD BUY ZONE 2650 - 2646\nSL 2640\nTP1 2655\nTP2 2660")
        before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
        assert before
        run = Run(tmp_path)
        assert run.page.telegram.all_trades() == []
        await run.page.message(2, "GOLD SELL ZONE 2650 - 2654\nSL 2660\nTP1 2645\nTP2 2640")
        assert {path: path.read_bytes() for path in before} == before

    asyncio.run(scenario())


# ---------- Arranque y cierre ----------


class Source:
    """Entrega un mensaje al arrancar y sigue escuchando."""

    status = FakeSource.status

    def __init__(self, text: str, posted: float) -> None:
        self._message = ChannelMessage(100, "FX KINGS - PULSE", 1, text, posted)

    async def run(self, on_message: Callable[[ChannelMessage], Awaitable[None]]) -> None:
        await on_message(self._message)
        await asyncio.Event().wait()


class OrderedBroker(FakeBroker):
    """Apunta cuándo se cierra la conexión respecto a la respuesta de la orden."""

    def __init__(self) -> None:
        super().__init__()
        self.steps: list[str] = []

    async def open_at_levels(self, *args: Any, **options: Any) -> Any:
        self.steps.append("enviada")
        fill = await super().open_at_levels(*args, **options)
        self.steps.append("respondida")
        return fill

    async def shutdown(self) -> None:
        self.steps.append("desconectado")


def test_closing_waits_for_the_order_and_then_disconnects(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        broker = OrderedBroker()
        broker.gate = asyncio.Event()
        text = "GOLD BUY ZONE 2650 - 2646\nSL 2640\nTP1 2655\nTP2 2660"
        monkeypatch.setattr(assembly, "create_broker", lambda _: Broker(broker, broker))
        monkeypatch.setattr(assembly, "create_source", lambda _: Source(text, time.time()))
        settings = make_settings(tmp_path)
        ServicePage(tmp_path).set_enabled(True)
        async with assembly.run_services(settings) as services:
            while "enviada" not in broker.steps:
                await asyncio.sleep(0.01)
            asyncio.get_running_loop().call_later(0.1, broker.gate.set)
        assert broker.steps == ["enviada", "respondida", "desconectado"]
        assert services.telegram_book.get(key(1)).ticket == 101
        names = {task.get_name() for task in asyncio.all_tasks()}
        assert not names & {"conexión", "señales", "datos en vivo", "backtest"}

    asyncio.run(asyncio.wait_for(scenario(), 10))


def test_failed_connection_is_told_and_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        broker = OrderedBroker()

        async def fail() -> Any:
            raise BrokerConnectionError("MetaTrader no está abierto")

        broker.connect = fail  # type: ignore[method-assign]
        monkeypatch.setattr(assembly, "create_broker", lambda _: Broker(broker, broker))
        with pytest.raises(BrokerConnectionError):
            async with assembly.run_services(make_settings(tmp_path)):
                pass
        assert broker.steps == ["desconectado"]

    asyncio.run(scenario())


def test_agent_filters_come_from_the_settings(tmp_path: Path) -> None:
    settings, broker = make_settings(tmp_path), FakeBroker()
    specs = {MAIN: GOLD}
    default = assembly.create_services(settings, Broker(broker, broker), specs, FakeSource())
    assert (default.agents.rules.min_probability, default.agents.rules.min_samples) == (None, 0)
    assert default.backtests.channel_reason(PULSE) is None
    strict = settings.model_copy(
        update={"auto_min_probability": 0.6, "auto_min_samples": 30, "require_profitable_telegram": True}
    )
    services = assembly.create_services(strict, Broker(broker, broker), specs, FakeSource())
    assert (services.agents.rules.min_probability, services.agents.rules.min_samples) == (0.6, 30)
    assert services.backtests.channel_reason(PULSE) is not None


def test_symbols_the_broker_does_not_have_are_left_out(tmp_path: Path) -> None:
    settings, broker = make_settings(tmp_path), FakeBroker()
    services = assembly.create_services(settings, Broker(broker, broker), {MAIN: GOLD}, FakeSource())
    assert list(services.books) == [MAIN]
    assert settings.symbols != (MAIN,)
