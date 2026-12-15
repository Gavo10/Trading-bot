"""Backtest, conexión, resultado por día y velas sueltas."""

import asyncio
import threading
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from app.domain import backtest
from app.domain.broker import DayResult
from app.repositories.broker.errors import BrokerConnectionError
from app.services.backtest_service import DOWNLOADING_RETRY, ERROR_RETRY, EVERY
from app.services.errors import InvalidRequestError
from tests.characterization.page_cases import JANUARY, JULY, LATEST_BAR, MAIN, OTHER, account_trade
from tests.characterization.service_cases import backtest_result
from tests.characterization.storage_cases import signal
from tests.fakes.market import START
from tests.fakes.page import ServicePage
from tests.unit.test_live_feed import bar


def run(work: Coroutine[Any, Any, None]) -> None:
    asyncio.run(work)


class BacktestPage(ServicePage):
    """Apunta cada cálculo en lugar de hacerlo."""

    def __init__(self, folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__(folder)
        self.runs: list[tuple[str, float]] = []
        self.failure: Exception | None = None
        self.broker.series = {tf: [bar(n) for n in range(2100)] for tf in ("M1", "M5", "M15")}

        def run_symbol(_: Any, point: float, contract: float, lot: float, *__: Any) -> Any:
            self.runs.append((OTHER if point < 0.001 else MAIN, lot))
            if self.failure:
                raise self.failure
            return [{"setup": "pullback", "tf": "M15", "name": "Pullback", **backtest_result("rentable")}]

        monkeypatch.setattr(backtest, "run_symbol", run_symbol)
        monkeypatch.setattr(backtest, "run_telegram", lambda *_: [{"name": "PULSE", **backtest_result("rentable")}])

    async def refresh(self, after: float = 0) -> list[tuple[str, float]]:
        self.clock.now += after
        self.runs.clear()
        await self.services.backtests.refresh_due()
        return list(self.runs)


def test_backtest_runs_at_start_every_three_hours_and_when_the_lot_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        page = BacktestPage(tmp_path, monkeypatch)
        backtests = page.services.backtests
        assert (backtests.results(MAIN), backtests.state().ready) == (None, False)
        assert await page.refresh() == [(MAIN, 0.03), (OTHER, 0.03)]
        results = backtests.results(MAIN)
        assert results is not None
        assert results["pullback", "M15"]["verdict"] == "rentable"
        assert backtests.state().ready
        assert backtests.study is not None
        assert backtests.study.computed_at == int(page.clock.now)
        assert await page.refresh(60) == []
        page.services.books[MAIN].set_lot(0.05)
        assert await page.refresh() == [(MAIN, 0.05)]
        assert await page.refresh(EVERY - 60) == [(OTHER, 0.03)]

    run(scenario())


def test_backtest_waits_for_the_history_and_retries_after_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def scenario() -> None:
        page = BacktestPage(tmp_path, monkeypatch)
        series, page.broker.series = page.broker.series, {"M5": page.broker.series["M5"]}  # falta M1
        assert await page.refresh() == [(OTHER, 0.03)]
        page.broker.series = series
        page.failure = RuntimeError("fallo")
        assert await page.refresh(DOWNLOADING_RETRY - 1) == []
        assert await page.refresh(1) == [(MAIN, 0.03)]
        page.failure = None
        assert await page.refresh(ERROR_RETRY - 1) == []
        assert page.services.backtests.results(MAIN) is None
        assert await page.refresh(1) == [(MAIN, 0.03)]

    run(scenario())


def test_backtest_does_not_block_the_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def scenario() -> None:
        page = BacktestPage(tmp_path, monkeypatch)
        release = threading.Event()
        monkeypatch.setattr(backtest, "run_symbol", lambda *_: release.wait(5) and [])
        task = asyncio.create_task(page.services.backtests.refresh_due())
        await asyncio.sleep(0.2)
        assert not task.done()
        await page.cycle()  # lo demás sigue
        release.set()
        await task

    run(scenario())


# ---------- Conexión ----------


def test_connection_comes_back_without_pages(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        connection, tries = page.services.connection, 0

        async def reconnect() -> bool:
            nonlocal tries
            tries += 1
            page.broker.responds = tries == 2
            return page.broker.responds

        page.broker.reconnect = reconnect  # type: ignore[method-assign]
        page.broker.responds = False
        await connection.check()
        assert not connection.status.responds
        await connection.check()
        assert (connection.status.responds, tries) == (True, 2)
        await connection.check()
        assert tries == 2

    run(scenario())


@pytest.mark.parametrize("error", [BrokerConnectionError("muerto"), RuntimeError("fallo")])
def test_connection_errors_count_as_lost(tmp_path: Path, error: Exception) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)

        async def fail() -> Any:
            raise error

        page.broker.terminal_status = fail  # type: ignore[method-assign]
        await page.services.connection.check()
        assert not page.services.connection.status.responds

    run(scenario())


# ---------- Resultado por día ----------


def test_operated_days_follow_the_signals_of_every_symbol_without_metatrader(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.daily = {"all": [DayResult("2026-01-14", 1.0, 1)], "mobile": [], "telegram": []}
        before = await page.services.daily.refresh()
        assert before is not None
        assert sum(totals.trades for _, totals in before.operated) == 0
        for number, symbol in enumerate((MAIN, OTHER), 1):
            item = signal(1, symbol=symbol, ticket=number, status="archived", outcome_time=LATEST_BAR, pnl=2.5)
            page.set_signals(symbol, [item])
        page.broker.daily = None  # MetaTrader no responde
        after = await page.services.daily.refresh()
        assert after is not None
        assert after.account == before.account
        assert [(totals.trades, totals.profit) for _, totals in after.operated if totals.trades] == [(2, 5.0)]
        assert not [path for path in page.folder.rglob("*") if path.suffix in (".csv", ".xlsx")]

    run(scenario())


# ---------- Historial y velas ----------


def test_history_gives_the_real_instant_and_where_the_probability_comes_from(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.set_external({601: 0.4})
        page.record_odds(601, 0.45, "distancias")
        page.broker.history = [account_trade(601, close_time=JULY), account_trade(602, close_time=None, open_time=0)]
        known, unknown = (await page.services.history.read()).rows
        assert (known.prob_open, known.prob_basis, unknown.prob_basis) == (0.45, "distancias", None)
        assert known.open_utc == JANUARY - 2 * 3600
        assert known.close_utc == JULY - 3 * 3600  # verano en EE. UU.: el servidor va una hora más adelantado
        assert (unknown.open_utc, unknown.close_utc) == (None, None)

    run(scenario())


def test_invalid_chart_requests(tmp_path: Path) -> None:
    async def scenario() -> None:
        charts = ServicePage(tmp_path).services.charts
        for symbol, start, end, timeframe in (("X Y", START, None, None), ("XAUUSD+", START, START - 1, None)):
            with pytest.raises(InvalidRequestError):
                await charts.trade_bars(symbol, start, end, timeframe)

    run(scenario())
