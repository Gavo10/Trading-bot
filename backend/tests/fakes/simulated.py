"""Cuenta y órdenes simuladas, para las pruebas y la demostración: el programa no las usa.

Lee los precios de una fuente de mercado y guarda sus posiciones en un JSON.

El SL y el TP se revisan al consultar, con el último precio y con las velas M1 desde la última revisión, así que también
cuenta lo que pasó con el programa cerrado. Si una vela toca los dos, cuenta el SL.

No simula deslizamiento, comisiones, swap, margen, rechazos del broker, recotizaciones, demoras, horario de mercado ni
cuentas netting. El resultado queda en la moneda de beneficio del símbolo, sin convertir. En el minuto en que se abre
una posición o se cambian sus niveles solo cuentan los precios consultados, no toda su vela."""

import asyncio
import logging
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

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
    SymbolSpec,
)
from app.domain.models import Bar, Side, direction
from app.repositories.broker.errors import OrderRejectedError
from app.repositories.broker.interface import MarketData
from app.repositories.broker.rules import (
    COMMENT_LENGTH,
    DailyTotals,
    Levels,
    entry_levels,
    fixed_levels,
    levels_at_distance,
    newest_first,
)
from app.repositories.files import load_json, write_json
from app.repositories.records import RecordCodec

log = logging.getLogger(__name__)

START_BALANCE = 10_000.0
CURRENCY = "USD"  # en la que se miden las ganancias de los símbolos del bot

_TOLERANCE = 1e-9

ExitReason = Literal["tp", "sl", "app"]


@dataclass(frozen=True, slots=True)
class SimulatedExit:
    """Cierre de toda la posición o de una parte. `time`: si lo da una vela, la hora a la que abrió."""

    time: int
    price: float
    volume: float
    profit: float
    reason: ExitReason


@dataclass(frozen=True, slots=True, kw_only=True)
class SimulatedPosition:
    """`volume`: el de la apertura; `levels_time`: desde cuándo tiene su SL y su TP actuales."""

    ticket: int
    symbol: str
    side: Side
    opener: BotOpener
    comment: str
    volume: float
    contract_size: float
    entry: float
    sl: float
    tp: float
    sl_open: float
    tp_open: float
    open_time: int
    levels_time: int
    exits: tuple[SimulatedExit, ...] = ()

    @property
    def remaining(self) -> float:
        return round(self.volume - sum(e.volume for e in self.exits), 8)

    @property
    def realized(self) -> float:
        return sum(e.profit for e in self.exits)

    def close_price(self, quote: Quote) -> float:
        """Una compra se cierra al Bid y una venta al Ask."""
        return quote.bid if self.side == "long" else quote.ask

    def floating(self, quote: Quote) -> float:
        return self._profit(self.close_price(quote), self.remaining)

    def _profit(self, price: float, volume: float) -> float:
        return direction(self.side) * (price - self.entry) * volume * self.contract_size

    def closed(self, time: int, price: float, volume: float, reason: ExitReason) -> "SimulatedPosition":
        done = SimulatedExit(time, price, volume, self._profit(price, volume), reason)
        return replace(self, exits=(*self.exits, done))

    def touched(self, start: float, high: float, low: float) -> tuple[float, ExitReason] | None:
        """Precio y motivo del cierre si el recorrido desde `start`, en su precio de cierre, toca el SL o el TP. Si
        `start` ya está más allá del SL (un hueco), cierra en `start`."""
        long = self.side == "long"
        if self.sl and (low <= self.sl if long else high >= self.sl):
            return min(self.sl, start) if long else max(self.sl, start), "sl"
        if self.tp and (high >= self.tp if long else low <= self.tp):
            return self.tp, "tp"
        return None


_CODEC = RecordCodec(SimulatedPosition)


class SimulatedTrading:
    def __init__(self, market: MarketData, path: Path) -> None:
        self._market = market
        self._path = path
        saved = _CODEC.decode_all(path, ((str(n), raw) for n, raw in enumerate(load_json(path, list))))
        self._positions = {position.ticket: position for position in saved.values()}
        self._reviewed: dict[int, int] = {}  # posición -> última vela M1 revisada
        self._lock = asyncio.Lock()

    # ---------- Consultas ----------

    async def account(self) -> Account | None:
        async with self._lock:
            quotes = await self._review(self._open())
        if quotes is None:
            return None
        balance = START_BALANCE + sum(p.realized for p in self._positions.values())
        floating = sum(p.floating(quotes[p.symbol]) for p in self._open())
        return Account(round(balance, 2), round(balance + floating, 2), CURRENCY, demo=True)

    async def positions(self, symbol: str, *, urgent: bool = False) -> list[Position] | None:
        async with self._lock:
            quotes = await self._review(self._open(symbol), urgent=urgent)
        if quotes is None:
            return None
        return [
            Position(
                ticket=p.ticket,
                side=p.side,
                volume=p.remaining,
                entry=p.entry,
                sl=p.sl,
                tp=p.tp,
                profit=round(p.floating(quotes[symbol]), 2),
                time=p.open_time,
                origin="expert",
            )
            for p in self._open(symbol)
        ]

    async def position_status(self, ticket: int, *, urgent: bool = False) -> PositionStatus | None:
        async with self._lock:
            found = await self._current(ticket, urgent=urgent)
        if found is None:
            return None
        position, quote = found
        if quote is not None:
            profit = round(position.floating(quote) + position.realized, 2)
            return OpenStatus(position.sl, position.tp, profit, position.remaining)
        last = position.exits[-1]
        outcomes: dict[ExitReason, PositionOutcome] = {"tp": "won", "sl": "lost", "app": "closed"}
        return ClosedStatus(outcomes[last.reason], last.price, round(position.realized, 2), last.time)

    async def trade_history(self) -> list[AccountTrade] | None:
        async with self._lock:
            quotes = await self._review(self._open())
        if quotes is None:
            return None
        return newest_first(_account_trade(p, quotes.get(p.symbol)) for p in self._positions.values())

    async def daily_results(self, symbol: str, days: int) -> DailyResults | None:
        totals = await self._daily_totals(symbol)
        return None if totals is None else totals.last_days(days)

    async def daily_between(self, symbol: str, first: date, last: date) -> DailyResults | None:
        totals = await self._daily_totals(symbol)
        return None if totals is None else totals.between(first, last)

    async def _daily_totals(self, symbol: str) -> DailyTotals | None:
        async with self._lock:
            reviewed = await self._review(self._open())
        quote = await self._market.quote(symbol)
        if reviewed is None or quote is None:
            return None
        totals = DailyTotals(datetime.now(UTC).date())
        totals.see(quote.time)
        for position in self._positions.values():
            for done in position.exits:
                totals.add(done.time, position.opener, done.profit, closes=True)
        return totals

    async def find_fill(
        self,
        symbol: str,
        side: Side,
        opener: BotOpener,
        comment: str,
        since: int,
        exclude: Collection[int] = (),
    ) -> Fill | None:
        wanted = (symbol, side, opener, comment[:COMMENT_LENGTH])
        for p in self._positions.values():
            matches = (p.symbol, p.side, p.opener, p.comment) == wanted and p.open_time >= since
            if matches and p.ticket not in exclude:
                return _to_fill(p)
        return None

    # ---------- Órdenes ----------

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
        return await self._open_market(
            symbol, side, lot, levels_at_distance(side, sl_distance, tp_distance), comment, opener
        )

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
        return await self._open_market(symbol, side, lot, fixed_levels(side, sl, tp, skip_if_reached), comment, opener)

    async def _open_market(
        self, symbol: str, side: Side, lot: float, levels: Levels, comment: str, opener: BotOpener
    ) -> Fill:
        async with self._lock:
            spec = await self._spec(symbol)
            quote = await self._market.quote(symbol, urgent=True)
            if quote is None:
                raise _no_response()
            price = quote.ask if side == "long" else quote.bid
            sl, tp = entry_levels(levels, price, spec.digits, spec.stops_level * spec.point)
            _check_volume(lot, spec, "la orden")
            position = SimulatedPosition(
                ticket=self._next_ticket(quote.time),
                symbol=symbol,
                side=side,
                opener=opener,
                comment=comment[:COMMENT_LENGTH],
                volume=lot,
                contract_size=spec.contract_size,
                entry=price,
                sl=sl,
                tp=tp,
                sl_open=sl,
                tp_open=tp,
                open_time=quote.time,
                levels_time=quote.time,
            )
            self._store(position)
        log.info("Simulado: %s %s lotes de %s a %s (#%s)", side, lot, symbol, price, position.ticket)
        return _to_fill(position)

    def _next_ticket(self, time: int) -> int:
        """Negativo, para que nunca coincida con uno de MetaTrader. Parte de la hora para no repetir los de un archivo
        que se haya perdido."""
        return min(-time, min(self._positions, default=0) - 1)

    async def modify_position(self, ticket: int, sl: float, tp: float) -> bool:
        async with self._lock:
            position, quote = await self._to_change(ticket)
            if quote is None:
                return False
            spec = await self._spec(position.symbol)
            sl, tp = round(sl, spec.digits), round(tp, spec.digits)
            if (sl, tp) == (position.sl, position.tp):
                return True
            price, sign = position.close_price(quote), direction(position.side)
            gaps = ([sign * (price - sl)] if sl else []) + ([sign * (tp - price)] if tp else [])
            if any(gap <= 0 or gap < spec.stops_level * spec.point - _TOLERANCE for gap in gaps):
                raise OrderRejectedError("MetaTrader rechazó el cambio de SL/TP: Invalid stops (código 10016).")
            self._store(replace(position, sl=sl, tp=tp, levels_time=quote.time))
        return True

    async def close_position(self, ticket: int, comment: str, volume: float | None = None) -> bool:
        async with self._lock:
            position, quote = await self._to_change(ticket)
            if quote is None:
                return False
            lots = position.remaining
            if volume is not None and volume < lots:
                _check_volume(volume, await self._spec(position.symbol), "el cierre")
                lots = volume
            price = position.close_price(quote)
            self._store(position.closed(quote.time, price, lots, "app"))
        log.info("Simulado: #%s cerrada a %s (%s lotes, %s)", ticket, price, lots, comment)
        return True

    # ---------- Estado ----------

    def _open(self, symbol: str | None = None) -> list[SimulatedPosition]:
        return [p for p in self._positions.values() if p.remaining > 0 and symbol in (None, p.symbol)]

    async def _current(self, ticket: int, *, urgent: bool = False) -> tuple[SimulatedPosition, Quote | None] | None:
        """La posición ya revisada, con su precio si sigue abierta. None si no existe o no hay precio."""
        position = self._positions.get(ticket)
        if position is None:
            return None
        quotes = await self._review([position] if position.remaining > 0 else [], urgent=urgent)
        if quotes is None:
            return None
        position = self._positions[ticket]
        return position, quotes[position.symbol] if position.remaining > 0 else None

    async def _to_change(self, ticket: int) -> tuple[SimulatedPosition, Quote | None]:
        found = await self._current(ticket, urgent=True)
        if found is None:
            if ticket in self._positions:
                raise _no_response()
            raise OrderRejectedError(f"La posición #{ticket} no es del modo simulado.")
        return found

    async def _review(self, positions: list[SimulatedPosition], *, urgent: bool = False) -> dict[str, Quote] | None:
        """Cierra las posiciones que hayan tocado su SL o su TP. Devuelve el precio de cada símbolo, o None si falta
        alguno."""
        quotes = {}
        for symbol in {p.symbol for p in positions}:
            quote = await self._market.quote(symbol, urgent=urgent)
            spec = await self._market.symbol_spec(symbol)
            if quote is None or spec is None:
                return None
            quotes[symbol] = quote
            for position in (p for p in positions if p.symbol == symbol):
                await self._review_one(position, quote, spec.point)
        return quotes

    async def _review_one(self, position: SimulatedPosition, quote: Quote, point: float) -> None:
        # Solo velas que abrieron con los niveles actuales: en una anterior no se sabe qué precios son de antes.
        start = max(position.levels_time, self._reviewed.get(position.ticket, 0))
        bars = await self._market.bars_range(position.symbol, "M1", start, quote.time)
        price = position.close_price(quote)
        now = Bar(quote.time, price, price, price, price)
        for bar in (*bars, now):
            cost = 0.0 if position.side == "long" else bar.spread * point
            if hit := position.touched(bar.open + cost, bar.high + cost, bar.low + cost):
                exit_price, reason = hit
                self._store(position.closed(bar.time, exit_price, position.remaining, reason))
                log.info("Simulado: #%s cerrada en su %s a %s", position.ticket, reason.upper(), exit_price)
                return
        if bars:
            self._reviewed[position.ticket] = bars[-1].time

    async def _spec(self, symbol: str) -> SymbolSpec:
        spec = await self._market.symbol_spec(symbol)
        if spec is None:
            raise _no_response()
        return spec

    def _store(self, position: SimulatedPosition) -> None:
        """Si no se puede escribir, lo registra: sigue en memoria y se guarda con el siguiente cambio."""
        self._positions[position.ticket] = position
        try:
            write_json(self._path, [_CODEC.encode(p) for p in self._positions.values()], ensure_ascii=False)
        except OSError:
            log.exception("No se pudo guardar %s", self._path.name)


def _no_response() -> OrderRejectedError:
    return OrderRejectedError("MetaTrader 5 no responde: no hay precio del símbolo.")


def _check_volume(volume: float, spec: SymbolSpec, what: str) -> None:
    steps = volume / spec.volume_step
    if not spec.volume_min <= volume <= spec.volume_max or abs(steps - round(steps)) > 1e-6:
        raise OrderRejectedError(f"MetaTrader no aceptaría {what}: Invalid volume (código 10014).")


def _to_fill(p: SimulatedPosition) -> Fill:
    return Fill(p.ticket, p.entry, p.sl, p.tp, p.volume, p.open_time)


def _account_trade(p: SimulatedPosition, quote: Quote | None) -> AccountTrade:
    last = None if p.remaining > 0 else p.exits[-1]
    return AccountTrade(
        position=p.ticket,
        symbol=p.symbol,
        side=p.side,
        volume=p.volume if last else p.remaining,
        open_time=p.open_time,
        entry=p.entry,
        sl=p.sl,
        tp=p.tp,
        sl_open=p.sl_open,
        tp_open=p.tp_open,
        sl_tp_from="close" if last else "now",
        close_time=last.time if last else None,
        exit=sum(e.price * e.volume for e in p.exits) / p.volume if last else None,
        profit=round(p.realized if last or quote is None else p.floating(quote), 2),
        opened_by=p.opener,
        closed_by=last.reason if last else None,
        comment=p.comment,
        is_open=last is None,
    )
