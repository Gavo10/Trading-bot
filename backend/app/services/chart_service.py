"""Velas que se piden sueltas: las anteriores de la gráfica, las de una operación del historial y las de Fibonacci."""

import asyncio
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from app.domain import patterns
from app.domain.models import CHART_TIMEFRAMES, TIMEFRAME_SECONDS, Bar
from app.domain.results import Fibonacci
from app.repositories.broker.interface import MarketData
from app.services.errors import InvalidRequestError
from app.services.market_scanner import MarketScanner
from app.services.server_clock import ServerClock

MAX_OLDER_BARS = 3000
RETRY_DELAY = 0.5  # si el terminal no tiene unas velas, las pide al broker y tarda un momento

# Velas de una operación. Si no se elige temporalidad, la más corta en la que ocupe como mucho TRADE_SPAN velas.
TRADE_TIMEFRAMES = ("M1", "M5", "M15", "M30", "H1", "H4")
TRADE_SPAN = 120
TRADE_BEFORE = 40
TRADE_AFTER = 25
TRADE_MAX_BARS = 2000

FIBONACCI_BARS = 200
FIBONACCI_MAX_BARS = 2000
_FIBONACCI_MARGIN = 20  # velas antes del comienzo del impulso

_SYMBOL = re.compile(r"[A-Za-z0-9._#+\-]{1,32}")
_UNKNOWN_TIMEFRAME = "Temporalidad desconocida."


@dataclass(frozen=True, slots=True)
class OlderBars:
    """`max_bars`: si no hay más velas, las que deja leer el terminal («Máx. barras»)."""

    bars: list[Bar]
    max_bars: int | None


@dataclass(frozen=True, slots=True)
class TradeBars:
    """`wanted`: la temporalidad que tocaba; `timeframe`: la que tiene velas, o None. `partial`: no llegan hasta la
    apertura. `now`: hora del servidor."""

    timeframe: str | None
    wanted: str
    bars: list[Bar]
    partial: bool
    now: int


@dataclass(frozen=True, slots=True)
class FibonacciChart:
    """Impulso actual del símbolo principal y las velas para dibujarlo."""

    fib: Fibonacci | None
    bars: list[Bar]


class ChartService:
    """`scanners`: por símbolo, el principal primero."""

    def __init__(
        self,
        market: MarketData,
        scanners: Mapping[str, MarketScanner],
        server_clock: ServerClock,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._market, self._scanners, self._server_clock, self._sleep = market, scanners, server_clock, sleep

    async def _retry(self, attempts: int, read: Callable[[], Awaitable[list[Bar]]]) -> list[Bar]:
        for attempt in range(attempts):
            if attempt:
                await self._sleep(RETRY_DELAY)
            if bars := await read():
                return bars
        return []

    async def older_bars(self, symbol: str, timeframe: str, before: int, count: int = MAX_OLDER_BARS) -> OlderBars:
        """Las que abrieron antes de `before`. `symbol`: su nombre en el broker."""
        if timeframe not in CHART_TIMEFRAMES:
            raise InvalidRequestError(_UNKNOWN_TIMEFRAME)
        count = max(1, min(count, MAX_OLDER_BARS))
        bars = await self._retry(3, lambda: self._market.bars_before(symbol, timeframe, before, count))
        return OlderBars(bars, None if bars else await self._market.max_bars())

    async def trade_bars(
        self, symbol: str, start: int, end: int | None = None, timeframe: str | None = None
    ) -> TradeBars:
        """Velas desde un poco antes de abrir una operación hasta un poco después de cerrarla, en hora del servidor. Si
        el terminal no tiene tan antiguas en esa temporalidad, en la siguiente que las tenga."""
        if timeframe is not None and timeframe not in TRADE_TIMEFRAMES:
            raise InvalidRequestError(_UNKNOWN_TIMEFRAME)
        if not _SYMBOL.fullmatch(symbol):
            raise InvalidRequestError("Símbolo no válido.")
        now = self._server_clock.now(await self._server_clock.measured_offset())
        end = min(end or now, now)
        if end < start:
            raise InvalidRequestError("El cierre es anterior a la apertura.")
        wanted = timeframe or _trade_timeframe(end - start)
        best = TradeBars(None, wanted, [], partial=False, now=now)
        for tf in TRADE_TIMEFRAMES[TRADE_TIMEFRAMES.index(wanted) :]:
            bars = await self._bars_around(symbol, tf, start, end)
            if bars and bars[0].time <= start:
                return TradeBars(tf, wanted, bars, partial=False, now=now)
            if bars and not best.bars:  # por si ninguna llega hasta la apertura
                best = TradeBars(tf, wanted, bars, partial=True, now=now)
        return best

    async def _bars_around(self, symbol: str, tf: str, start: int, end: int) -> list[Bar]:
        step = TIMEFRAME_SECONDS[tf]
        if max(end - start, 60) / step + TRADE_BEFORE + TRADE_AFTER > TRADE_MAX_BARS:
            return []
        first, last = start - start % step - TRADE_BEFORE * step, end + TRADE_AFTER * step
        return await self._retry(2, lambda: self._market.bars_range(symbol, tf, first, last))

    async def fibonacci(self, timeframe: str) -> FibonacciChart:
        if timeframe not in patterns.TIMEFRAMES:
            raise InvalidRequestError(_UNKNOWN_TIMEFRAME)
        scanner = next(iter(self._scanners.values()))
        symbol, levels = scanner.book.spec.name, scanner.levels.get(timeframe)
        fib = levels["fib"] if levels else None
        bars = await self._market.bars(symbol, timeframe, FIBONACCI_BARS)
        if fib and bars and fib["a"]["time"] < bars[0].time:
            missing = (bars[0].time - fib["a"]["time"]) // TIMEFRAME_SECONDS[timeframe]
            count = min(FIBONACCI_BARS + missing + _FIBONACCI_MARGIN, FIBONACCI_MAX_BARS)
            bars = await self._market.bars(symbol, timeframe, count)
        return FibonacciChart(fib, bars)


def _trade_timeframe(duration: int) -> str:
    fits = (tf for tf in TRADE_TIMEFRAMES if max(duration, 60) / TIMEFRAME_SECONDS[tf] <= TRADE_SPAN)
    return next(fits, TRADE_TIMEFRAMES[-1])
