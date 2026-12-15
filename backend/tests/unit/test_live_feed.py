"""Datos en vivo: una lectura para todas las páginas, y ninguna frena a las demás."""

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any, get_type_hints

import pytest

from app.domain.models import Bar
from app.repositories.broker.errors import BrokerConnectionError
from app.services.live_feed import ConnectionLost, History, LiveFeed, Subscription
from app.services.page_state import Update
from tests.characterization.page_cases import BUY, MAIN, OTHER
from tests.characterization.service_cases import signal
from tests.fakes.market import START
from tests.fakes.page import ServicePage


def run(work: Coroutine[Any, Any, None]) -> None:
    asyncio.run(work)


def bar(number: int, close: float = 2650.0) -> Bar:
    return Bar(START + number * 900, 2650.0, 2651.0, 2649.0, close, 1, 20)


class CountingPage(ServicePage):
    """Apunta cada lectura de velas y de la cuenta."""

    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self.reads: list[Any] = []
        bars, account = self.broker.bars, self.broker.account

        async def count_bars(symbol: str, timeframe: str, count: int) -> list[Bar]:
            self.reads.append((symbol, timeframe, count))
            return await bars(symbol, timeframe, count)

        async def count_account() -> Any:
            self.reads.append("cuenta")
            return await account()

        self.broker.bars, self.broker.account = count_bars, count_account  # type: ignore[method-assign]
        self.broker.series = {tf: [bar(n) for n in range(10)] for tf in ("M15", "H1")}

    @property
    def feed(self) -> LiveFeed:
        return self.services.feed


async def received(subscription: Subscription) -> Any:
    return await asyncio.wait_for(subscription.next(), 0.1)


async def is_empty(subscription: Subscription) -> bool:
    try:
        await asyncio.wait_for(subscription.next(), 0.01)
    except TimeoutError:
        return True
    return False


def test_a_page_gets_the_history_and_then_only_the_changes(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = CountingPage(tmp_path)
        page.services.books[MAIN].set_lot(0.05)
        with page.feed.subscribe() as subscription:
            await page.feed.publish()
            history, first = await received(subscription), await received(subscription)
            assert isinstance(history, History)
            assert (history.symbol, history.main, history.timeframe, history.lot) == (MAIN, MAIN, "M15", 0.05)
            assert (list(history.symbols), len(history.bars), history.utc_offset) == ([MAIN, OTHER], 10, 2)
            assert "bars" not in first  # ya están en el historial
            assert (first["broker_connected"], first["account"].balance) == (True, 10_000.0)
            await page.feed.publish()
            assert await is_empty(subscription)
            page.broker.series["M15"][-1] = bar(9, 2652.0)
            await page.feed.publish()
            assert await received(subscription) == {"bars": [bar(9, 2652.0)]}
            page.broker.series["M15"][-1] = bar(9, 2653.0)
            page.broker.series["M15"].append(bar(10))
            await page.feed.publish()
            assert await received(subscription) == {"bars": [bar(9, 2653.0), bar(10)]}  # la anterior, con su cierre

    run(scenario())


def test_many_pages_share_one_reading(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = CountingPage(tmp_path)
        feed = page.feed
        with feed.subscribe() as a, feed.subscribe("xauusd", "M15") as b, feed.subscribe(MAIN, "H1") as c:
            await feed.publish()
            page.reads.clear()
            page.clock.now += 5
            await feed.publish()
            assert sorted(map(str, page.reads)) == ["('XAUUSD+', 'H1', 2)", "('XAUUSD+', 'M15', 2)", "cuenta"]
            assert [(await received(s)).timeframe for s in (a, b, c)] == ["M15", "M15", "H1"]

    run(scenario())


def test_unknown_symbol_or_timeframe_use_the_defaults(tmp_path: Path) -> None:
    async def scenario() -> None:
        with CountingPage(tmp_path).feed.subscribe("NADA", "D1") as subscription:
            assert (subscription.symbol, subscription.timeframe) == (MAIN, "M15")

    run(scenario())


def test_without_pages_nothing_is_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.live_feed.INTERVAL", 0)

    async def scenario() -> None:
        page = CountingPage(tmp_path)
        task = asyncio.create_task(page.feed.run())
        await asyncio.sleep(0.02)
        assert page.reads == []
        with page.feed.subscribe() as subscription:
            await received(subscription)
        await asyncio.sleep(0.01)
        page.reads.clear()
        await asyncio.sleep(0.02)
        assert page.reads == []
        task.cancel()

    run(scenario())


def test_a_slow_page_gets_the_latest_and_does_not_pile_up(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = CountingPage(tmp_path)
        with page.feed.subscribe() as slow, page.feed.subscribe() as fast:
            for number in range(10, 1500):
                page.broker.series["M15"].append(bar(number))
                await page.feed.publish()
                await received(fast)
                assert len(slow._changes.get("bars", ())) <= 500
            while len(slow._changes) > 0 or slow._first is not None:
                last = await received(slow)
            bars = last.bars if isinstance(last, History) else last["bars"]
            assert bars[-1] == bar(1499)

    run(scenario())


def test_a_gap_in_the_bars_sends_the_history_again(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = CountingPage(tmp_path)
        with page.feed.subscribe() as subscription:
            await page.feed.publish()
            await received(subscription)
            page.broker.series["M15"] += [bar(n) for n in range(10, 14)]  # el equipo estuvo suspendido
            await page.feed.publish()
            await page.feed.publish()
            history = await received(subscription)
            assert isinstance(history, History)
            assert len(history.bars) == 14

    run(scenario())


def test_lost_connection_is_told_once_and_recovery_starts_again(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = CountingPage(tmp_path)
        connection = page.services.connection
        with page.feed.subscribe() as subscription:
            await page.feed.publish()
            page.broker.responds = False
            for _ in range(3):
                await connection.check()
                await page.feed.publish()
            assert isinstance(await received(subscription), ConnectionLost)
            assert await is_empty(subscription)
            page.broker.responds = True
            await connection.check()
            await page.feed.publish()
            assert isinstance(await received(subscription), History)
            assert "account" in await received(subscription)

    run(scenario())


def test_history_still_downloading_is_waited_for_a_while(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = CountingPage(tmp_path)
        page.broker.series = {}
        with page.feed.subscribe() as subscription:
            for _ in range(20):
                await page.feed.publish()
            assert await is_empty(subscription)
            await page.feed.publish()
            assert (await received(subscription)).bars == []

    run(scenario())


def test_an_error_does_not_stop_the_feed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.live_feed.INTERVAL", 0)

    async def scenario() -> None:
        page = CountingPage(tmp_path)
        errors: list[Exception] = [BrokerConnectionError("corte"), RuntimeError("fallo")]
        account = page.broker.account

        async def fail() -> Any:
            if errors:
                raise errors.pop()
            return await account()

        page.broker.account = fail  # type: ignore[method-assign]
        task = asyncio.create_task(page.feed.run())
        with page.feed.subscribe() as subscription:
            assert isinstance(await received(subscription), History)
        task.cancel()

    run(scenario())


def test_alerts_wait_for_a_slow_page(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = CountingPage(tmp_path)
        with page.feed.subscribe(MAIN) as main, page.feed.subscribe(OTHER) as other:
            for number in range(30):
                signals = [signal(n, id=f"E{n}", symbol=OTHER) for n in range(number + 1)]
                page.set_signals(OTHER, signals)
                await page.feed.publish()
            await page.message(1, BUY)
            await page.feed.publish()
            await received(main)
            await received(other)
            alerts = (await received(main))["alerts"]
            assert [(a.symbol, a.item.id) for a in alerts] == [(OTHER, f"E{n}") for n in range(10, 30)]
            assert [(a.symbol, a.item.id, a.ttl) for a in (await received(other))["alerts"]] == [(MAIN, "100:1", 20)]

    run(scenario())


def test_every_field_of_the_original_page_has_a_source(tmp_path: Path) -> None:
    """Con todo calculado llegan los quince campos; la fase 6 los convierte en el mensaje del contrato."""

    async def scenario() -> None:
        page = CountingPage(tmp_path)
        page.broker.daily = {"all": [], "mobile": [], "telegram": []}
        services = page.services
        await services.daily.refresh()
        for symbol, book in services.books.items():
            await services.monitor.refresh_external(book, force=True)
            page.services.feed._page._scanners[symbol].chart_zones["M15"] = []
        with page.feed.subscribe() as subscription:
            await page.feed.publish()
            page.broker.series["M15"].append(bar(10))
            page.set_signals(OTHER, [signal(1, id="E1", symbol=OTHER)])
            await page.feed.publish()
            await received(subscription)
            update = await received(subscription)
        assert set(update) == set(get_type_hints(Update))
        assert (update["zones_agent"].ready, update["zones_agent"].active) == (False, {MAIN: 0, OTHER: 0})

    run(scenario())
