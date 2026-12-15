"""Cuenta y órdenes del modo simulado, con una fuente de mercado falsa."""

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, datetime, tzinfo
from pathlib import Path

import pytest

from app.domain.broker import ClosedStatus, DayResult, Fill, OpenStatus, PositionStatus
from app.domain.models import Bar, Side
from app.repositories.broker import simulated
from app.repositories.broker.errors import OrderRejectedError
from app.repositories.broker.simulated import START_BALANCE, SimulatedTrading
from tests.fakes.market import GOLD, START, FakeMarket


class Session:
    """Atajos sin `await` sobre el broker simulado."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.market = FakeMarket()
        self.trading = SimulatedTrading(self.market, path)

    def restart(self) -> None:
        self.trading = SimulatedTrading(self.market, self.path)

    def open(self, side: Side = "long", lot: float = 0.03, sl: float = 5.0) -> Fill:
        return asyncio.run(self.trading.open_by_distance(GOLD.name, side, lot, sl, 20.0, "bot rsi M15", "app"))

    def open_at(self, side: Side, sl: float, tp: float, skip: float | None = None) -> Fill:
        return asyncio.run(self.trading.open_at_levels(GOLD.name, side, 0.01, sl, tp, "TG", skip))

    def modify(self, ticket: int, sl: float, tp: float) -> bool:
        return asyncio.run(self.trading.modify_position(ticket, sl, tp))

    def close(self, ticket: int, volume: float | None = None) -> bool:
        return asyncio.run(self.trading.close_position(ticket, "cierre", volume))

    def status(self, ticket: int) -> PositionStatus | None:
        return asyncio.run(self.trading.position_status(ticket))


@pytest.fixture
def session(tmp_path: Path) -> Session:
    return Session(tmp_path / "simulado.json")


def minute(number: int, high: float, low: float, start: float = 2650.0) -> Bar:
    return Bar(START + number * 60, start, high, low, start, spread=20)


# ---------- Abrir ----------


def test_buys_at_ask_and_sells_at_bid_with_negative_tickets(session: Session) -> None:
    assert session.open("long") == Fill(-START, 2650.2, 2645.2, 2670.2, 0.03, START)
    assert session.open("short") == Fill(-START - 1, 2650.0, 2655.0, 2630.0, 0.03, START)


def test_tickets_are_not_reused_if_the_file_is_lost(session: Session) -> None:
    first = session.open()
    session.path.unlink()
    session.restart()
    session.market.move(2650.0)

    assert session.open().ticket < first.ticket


@pytest.mark.parametrize(
    ("order", "reason"),
    [
        (lambda s: s.open(sl=0.2), "demasiado cerca"),
        (lambda s: s.open_at("long", 2651.0, 2670.0), "ya pasó el SL"),
        (lambda s: s.open_at("short", 2655.0, 2630.0, 2650.0), "ya llegó al TP1"),
        (lambda s: s.open_at("long", 2640.0, 2650.0), "ya pasó el TP"),
        (lambda s: s.open(lot=0.001), "Invalid volume"),
        (lambda s: s.open(lot=0.015), "Invalid volume"),
        (lambda s: s.open(lot=51.0), "Invalid volume"),
    ],
)
def test_same_checks_as_a_real_order(session: Session, order: Callable[[Session], Fill], reason: str) -> None:
    with pytest.raises(OrderRejectedError, match=reason):
        order(session)

    assert not session.path.exists()


# ---------- SL, TP y cierres ----------


def test_profit_uses_contract_size_and_closing_price(session: Session) -> None:
    buy, sell = session.open("long"), session.open("short", lot=0.01)
    session.market.move(2652.0)

    assert session.status(buy.ticket) == OpenStatus(2645.2, 2670.2, 5.4, 0.03)  # (2652 - 2650,2) × 3 onzas
    assert session.status(sell.ticket) == OpenStatus(2655.0, 2630.0, -2.2, 0.01)  # (2650 - 2652,2) × 1 onza
    account = asyncio.run(session.trading.account())
    assert account is not None
    assert (account.balance, account.equity, account.demo) == (START_BALANCE, START_BALANCE + 3.2, True)


@pytest.mark.parametrize(
    ("side", "bid", "expected"),
    [
        ("long", 2670.2, ClosedStatus("won", 2670.2, 60.0, START + 90)),
        ("long", 2645.1, ClosedStatus("lost", 2645.1, -15.3, START + 90)),
        ("short", 2629.8, ClosedStatus("won", 2630.0, 60.0, START + 90)),
        ("short", 2654.8, ClosedStatus("lost", 2655.0, -15.0, START + 90)),
    ],
)
def test_current_price_closes_at_stop_or_target(
    session: Session, side: Side, bid: float, expected: ClosedStatus
) -> None:
    fill = session.open(side)
    session.market.move(bid, 90)

    assert session.status(fill.ticket) == expected


def test_candles_show_what_happened_between_queries(session: Session) -> None:
    session.market.move(2650.0)  # la vela de este minuto empezó antes de abrir
    buy, sell = session.open("long"), session.open("short")
    session.market.move(2650.0, 200)
    session.market.minutes = [minute(0, 2690.0, 2600.0), minute(1, 2654.7, 2646.0), minute(2, 2654.85, 2645.1)]

    assert session.status(buy.ticket) == ClosedStatus("lost", 2645.2, -15.0, START + 120)
    assert session.status(sell.ticket) == ClosedStatus("lost", 2655.0, -15.0, START + 120)  # Ask: 2654,85 + 0,20


def test_candle_with_both_levels_is_a_loss_and_a_gap_closes_at_its_open(session: Session) -> None:
    session.market.minutes = [minute(1, 2680.0, 2640.0, start=2643.0)]
    fill = session.open()
    session.market.move(2650.0, 100)

    assert session.status(fill.ticket) == ClosedStatus("lost", 2643.0, -21.6, START + 60)


def test_partial_close_moved_stop_and_final_result(session: Session) -> None:
    fill = session.open()
    session.market.move(2655.2, 70)
    assert session.close(fill.ticket, 0.01)
    assert session.modify(fill.ticket, 2650.204, 2670.2)
    assert session.status(fill.ticket) == OpenStatus(2650.2, 2670.2, 15.0, 0.02)
    session.market.minutes = [minute(1, 2656.0, 2649.0)]  # bajó hasta el SL nuevo, pero antes de moverlo
    assert isinstance(session.status(fill.ticket), OpenStatus)

    session.market.move(2650.2)

    assert session.status(fill.ticket) == ClosedStatus("lost", 2650.2, 5.0, START + 71)
    assert session.close(fill.ticket) is False
    assert session.modify(fill.ticket, 2640.0, 2680.0) is False


def test_close_takes_everything_if_more_is_asked(session: Session) -> None:
    fill = session.open()

    with pytest.raises(OrderRejectedError, match="Invalid volume"):
        session.close(fill.ticket, 0.005)
    assert session.close(fill.ticket, 1.0)
    assert session.status(fill.ticket) == ClosedStatus("closed", 2650.0, -0.6, START)


def test_wrong_or_close_stops_are_refused(session: Session) -> None:
    fill = session.open()

    for sl, tp in ((2650.0, 2670.0), (2649.9, 2670.0), (2645.0, 2649.0), (2645.0, 2650.1)):
        with pytest.raises(OrderRejectedError, match="10016"):
            session.modify(fill.ticket, sl, tp)
    assert session.modify(fill.ticket, 2649.8, 0.0)
    assert session.modify(fill.ticket, 2649.8, 0.0)


def test_real_tickets_are_not_touched(session: Session) -> None:
    assert session.status(900) is None
    with pytest.raises(OrderRejectedError, match="no es del modo simulado"):
        session.modify(900, 2640.0, 2670.0)
    with pytest.raises(OrderRejectedError, match="no es del modo simulado"):
        session.close(900)


# ---------- Consultas y archivo ----------


def test_without_price_nothing_is_known(session: Session) -> None:
    fill = session.open()
    session.market.responds = False

    assert session.status(fill.ticket) is None
    assert asyncio.run(session.trading.positions(GOLD.name)) is None
    assert asyncio.run(session.trading.account()) is None
    assert asyncio.run(session.trading.trade_history()) is None
    assert asyncio.run(session.trading.daily_results(GOLD.name, 2)) is None
    with pytest.raises(OrderRejectedError, match="no responde"):
        session.open()
    with pytest.raises(OrderRejectedError, match="no responde"):
        session.close(fill.ticket)


def test_positions_survive_a_restart(session: Session) -> None:
    fill, closed = session.open(), session.open("short")
    session.close(fill.ticket, 0.01)
    session.close(closed.ticket)
    before = session.status(fill.ticket), session.status(closed.ticket)

    session.restart()

    assert (session.status(fill.ticket), session.status(closed.ticket)) == before
    saved = json.loads(session.path.read_text(encoding="utf-8"))
    assert [item["ticket"] for item in saved] == [fill.ticket, closed.ticket]


def test_stop_touched_while_the_program_was_closed(session: Session) -> None:
    fill = session.open()
    session.market.minutes = [minute(5, 2650.0, 2640.0)]
    session.market.move(2660.0, 600)

    session.restart()

    assert session.status(fill.ticket) == ClosedStatus("lost", 2645.2, -15.0, START + 300)


def test_failed_save_keeps_the_position_in_memory(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_: object, **__: object) -> None:
        raise PermissionError(13, "abierto en otro programa")

    monkeypatch.setattr(simulated, "write_json", blocked)

    assert isinstance(session.status(session.open().ticket), OpenStatus)


def test_history_and_positions(session: Session) -> None:
    telegram = session.open_at("long", 2645.0, 2670.0)
    session.market.move(2660.2, 600)
    session.close(telegram.ticket)
    fill = session.open("short", lot=0.02)
    session.close(fill.ticket, 0.01)

    [running, done] = asyncio.run(session.trading.trade_history()) or []
    assert (running.position, running.is_open, running.volume, running.profit) == (fill.ticket, True, 0.01, -0.2)
    assert (done.opened_by, done.closed_by, done.exit, done.profit) == ("telegram", "app", 2660.2, 10.0)
    [position] = asyncio.run(session.trading.positions(GOLD.name)) or []
    assert (position.ticket, position.side, position.volume) == (fill.ticket, "short", 0.01)


def test_daily_results_by_group(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    class Clock(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> "Clock":
            return cls.fromtimestamp(START, tz or UTC)

    monkeypatch.setattr(simulated, "datetime", Clock)
    session.close(session.open_at("long", 2645.0, 2670.0).ticket)
    session.market.move(2650.0, 86400)
    session.close(session.open(lot=0.01).ticket)

    results = asyncio.run(session.trading.daily_results(GOLD.name, 2))

    assert results == {
        "all": [DayResult("2026-01-14", -0.2, 1), DayResult("2026-01-15", -0.2, 1)],
        "mobile": [DayResult("2026-01-14", 0.0, 0), DayResult("2026-01-15", 0.0, 0)],
        "telegram": [DayResult("2026-01-14", -0.2, 1), DayResult("2026-01-15", 0.0, 0)],
    }


def test_find_fill(session: Session) -> None:
    fill = session.open()

    assert asyncio.run(session.trading.find_fill(GOLD.name, "long", "app", "bot rsi M15", START)) == fill
    assert asyncio.run(session.trading.find_fill(GOLD.name, "long", "app", "bot rsi M15", START + 1)) is None
    assert asyncio.run(session.trading.find_fill(GOLD.name, "long", "auto", "bot rsi M15", START)) is None
    assert asyncio.run(session.trading.find_fill(GOLD.name, "short", "app", "bot rsi M15", START)) is None
    assert asyncio.run(session.trading.find_fill(GOLD.name, "long", "app", "bot rsi M15", START, {fill.ticket})) is None
