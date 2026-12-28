"""Broker falso (`MarketData` y `Trading`) que apunta cada orden y responde lo que pida la prueba."""

import asyncio
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from datetime import date
from typing import cast

from app.domain.broker import (
    Account,
    AccountTrade,
    BotOpener,
    ClosedStatus,
    DailyResults,
    Fill,
    OpenStatus,
    Position,
    PositionOutcome,
    PositionStatus,
    Quote,
)
from app.domain.models import Bar, Side, direction
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.rules import fixed_levels
from tests.fakes.market import FakeMarket

CONTRACT = 100.0

type Order = tuple[object, ...]


@dataclass(frozen=True)
class Reply:
    """Respuesta a una orden. `executes`: si entra, aunque `error` diga otra cosa."""

    error: Exception | None = None
    executes: bool = False


@dataclass(frozen=True)
class Deal:
    """Posición con quién la abrió. `closed`: cómo terminó."""

    position: Position
    symbol: str
    opener: BotOpener | None
    comment: str
    realized: float = 0.0
    closed: ClosedStatus | None = None


class FakeBroker(FakeMarket):
    """`orders`: lo enviado, en orden. `gate`: si se pone, cada orden entra, pero la respuesta espera a que se abra."""

    def __init__(self, first_ticket: int = 101, step: int = 1) -> None:
        super().__init__()
        self.series: dict[str, list[Bar]] = {}
        self.deals: dict[int, Deal] = {}
        self.orders: list[Order] = []
        self.replies: list[Reply] = []
        self.gate: asyncio.Event | None = None
        self.history: list[AccountTrade] = []
        self.daily: DailyResults | None = None
        self.months: list[tuple[date, date]] = []  # meses pedidos para el calendario
        self.other_quotes: dict[str, Quote] = {}  # de los símbolos que no son el oro
        self.history_ready = True
        self._next_ticket, self._step = first_ticket, step
        self._late: list[Callable[[], object]] = []

    async def bars(self, symbol: str, timeframe: str, count: int) -> list[Bar]:
        return self.series.get(timeframe, [])[-count:]

    async def quote(self, symbol: str, *, urgent: bool = False) -> Quote | None:
        other = self.other_quotes.get(symbol) if self.responds else None
        return other or await super().quote(symbol, urgent=urgent)

    async def bars_history(self, symbol: str, timeframe: str, want: int) -> list[Bar]:
        return await self.bars(symbol, timeframe, want)

    async def bars_before(self, symbol: str, timeframe: str, before: int, count: int) -> list[Bar]:
        return [bar for bar in self.series.get(timeframe, []) if bar.time < before][-count:]

    async def bars_range(self, symbol: str, timeframe: str, start: int, end: int) -> list[Bar]:
        return [bar for bar in self.series.get(timeframe, []) if start <= bar.time <= end]

    # ---------- Situaciones ----------

    def price(self, bid: float, ask: float | None = None, seconds: int = 1) -> None:
        self.now = Quote(bid, round(bid + 0.2, 5) if ask is None else ask, self.now.time + seconds)

    def add(self, deal: Deal) -> int:
        self.deals[deal.position.ticket] = deal
        return deal.position.ticket

    def add_external(self, ticket: int, side: Side = "long", profit: float = 1.0, time: int = 0) -> None:
        position = Position(ticket, side, 0.01, 2650.0, 2640.0, 2670.0, profit, time, "mobile")
        self.add(Deal(position, "XAUUSD+", None, ""))

    def finish(self, ticket: int, outcome: PositionOutcome, price: float) -> None:
        """La posición se cierra en MetaTrader."""
        deal = self.deals[ticket]
        pnl = round(deal.realized + self._profit(deal.position, price, deal.position.volume), 2)
        self.deals[ticket] = replace(deal, closed=ClosedStatus(outcome, price, pnl, self.now.time))

    def touch_levels(self) -> None:
        """Cierra las posiciones que con el precio actual tocan su SL o su TP."""
        for ticket, deal in self.deals.items():
            p, price = deal.position, self._close_price(deal.position)
            if deal.closed is None and direction(p.side) * (price - p.sl) <= 0:
                self.finish(ticket, "lost", p.sl)
            elif deal.closed is None and direction(p.side) * (price - p.tp) >= 0:
                self.finish(ticket, "won", p.tp)

    def execute_late(self) -> None:
        """Entran ahora las órdenes cuya respuesta se perdió."""
        for execute in self._late:
            execute()
        self._late.clear()

    # ---------- Lecturas ----------

    def _is_open(self, ticket: int) -> bool:
        return ticket in self.deals and self.deals[ticket].closed is None

    def _profit(self, p: Position, price: float, volume: float) -> float:
        return direction(p.side) * (price - p.entry) * volume * CONTRACT

    def _close_price(self, p: Position) -> float:
        return self.now.bid if p.side == "long" else self.now.ask

    def _check_connection(self) -> None:
        if not self.responds:
            raise BrokerConnectionError("sin conexión")

    async def account(self) -> Account | None:
        return Account(10_000.0, 10_000.0, "USD", demo=True) if self.responds else None

    async def trade_history(self) -> list[AccountTrade] | None:
        return self.history if self.responds else None

    async def daily_results(self, symbol: str, days: int) -> DailyResults | None:
        return self.daily if self.responds else None

    async def daily_between(self, symbol: str, first: date, last: date) -> DailyResults | None:
        self.months.append((first, last))
        return self.daily if self.responds else None

    async def positions(self, symbol: str, *, urgent: bool = False) -> list[Position] | None:
        if not self.responds:
            return None
        return [d.position for d in self.deals.values() if d.symbol == symbol and d.closed is None]

    async def position_status(self, ticket: int, *, urgent: bool = False) -> PositionStatus | None:
        deal = self.deals.get(ticket)
        if deal is None or not self.responds:
            return None
        if deal.closed is not None:
            return deal.closed if self.history_ready else None
        p = deal.position
        floating = p.profit if deal.opener is None else self._profit(p, self._close_price(p), p.volume)
        return OpenStatus(p.sl, p.tp, round(floating + deal.realized, 2), p.volume)

    async def find_fill(
        self,
        symbol: str,
        side: Side,
        opener: BotOpener,
        comment: str,
        since: int,
        exclude: Collection[int] = (),
    ) -> Fill | None:
        self._check_connection()
        for ticket, d in self.deals.items():
            p = d.position
            if (d.symbol, p.side, d.opener) == (symbol, side, opener) and p.time >= since and ticket not in exclude:
                levels = (0.0, 0.0) if d.closed else (p.sl, p.tp)
                return Fill(ticket, p.entry, *levels, p.volume, p.time)
        return None

    # ---------- Órdenes ----------

    async def _send[T](self, order: Order, execute: Callable[[], T]) -> T:
        self._check_connection()
        self.orders.append(order)
        reply = self.replies.pop(0) if self.replies else Reply()
        result = execute() if reply.error is None or reply.executes else None
        if self.gate is not None:
            await self.gate.wait()
        if reply.error is None:
            return cast(T, result)
        if not reply.executes:
            self._late.append(execute)
        raise reply.error

    async def open_by_distance(
        self,
        symbol: str,
        side: Side,
        lot: float,
        sl_distance: float,
        tp_distance: float,
        comment: str,
        opener: BotOpener,
    ) -> Fill:
        sign = direction(side)

        def execute() -> Fill:
            entry = self.now.ask if side == "long" else self.now.bid
            sl, tp = round(entry - sign * sl_distance, 5), round(entry + sign * tp_distance, 5)
            ticket = self._next_ticket
            self._next_ticket += self._step
            position = Position(ticket, side, lot, entry, sl, tp, 0.0, self.now.time, "expert")
            self.add(Deal(position, symbol, opener, comment))
            return Fill(ticket, entry, sl, tp, lot, self.now.time)

        distances = round(sl_distance, 5), round(tp_distance, 5)
        return await self._send(("open", symbol, side, lot, *distances, comment, opener), execute)

    async def open_at_levels(
        self,
        symbol: str,
        side: Side,
        lot: float,
        sl: float,
        tp: float,
        comment: str,
        skip_if_reached: float | None = None,
        opener: BotOpener = "telegram",
    ) -> Fill:
        def execute() -> Fill:
            ticket = self._next_ticket
            self._next_ticket += self._step
            entry = self.now.ask if side == "long" else self.now.bid
            position = Position(ticket, side, lot, entry, sl, tp, 0.0, self.now.time, "expert")
            self.add(Deal(position, symbol, opener, comment))
            return Fill(ticket, entry, sl, tp, lot, self.now.time)

        self._check_connection()
        fixed_levels(side, sl, tp, skip_if_reached)(self.now.ask if side == "long" else self.now.bid)
        order = (
            "open_at",
            symbol,
            side,
            lot,
            sl,
            tp,
            comment,
            skip_if_reached,
            *(() if opener == "telegram" else (opener,)),
        )
        return await self._send(order, execute)

    async def modify_position(self, ticket: int, sl: float, tp: float) -> bool:
        """Como la real, no envía nada si los niveles ya son esos."""
        current = self.deals[ticket].position if self._is_open(ticket) else None
        if current and (current.sl, current.tp) == (round(sl, 5), round(tp, 5)):
            return True

        def execute() -> bool:
            if not self._is_open(ticket):
                return False
            deal = self.deals[ticket]
            self.deals[ticket] = replace(deal, position=replace(deal.position, sl=round(sl, 5), tp=round(tp, 5)))
            return True

        return await self._send(("modify", ticket, round(sl, 5), round(tp, 5)), execute)

    async def close_position(self, ticket: int, comment: str, volume: float | None = None) -> bool:
        def execute() -> bool:
            if not self._is_open(ticket):
                return False
            deal = self.deals[ticket]
            p, price = deal.position, self._close_price(deal.position)
            if volume is None or volume >= p.volume:
                self.finish(ticket, "closed", price)
                return True
            realized = deal.realized + self._profit(p, price, volume)
            left = replace(p, volume=round(p.volume - volume, 8))
            self.deals[ticket] = replace(deal, position=left, realized=realized)
            return True

        return await self._send(("close", ticket, comment, volume), execute)
