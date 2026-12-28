"""Backtest con Monte Carlo de cada símbolo y de los canales de Telegram, perfil de esos canales y estudio de Fibonacci.

Se calculan de uno en uno en un hilo, para no parar el programa, con el historial que deje leer el terminal. Sirven de
filtro a los agentes y se enseñan en la página.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from app.domain import backtest, ict, levels, patterns, telegram_lifecycle, telegram_profile, youtube
from app.domain.models import TIMEFRAME_SECONDS, Bar, ChannelSignal, TelegramTrade
from app.domain.results import Profile, ReceivedSignal, StrategyResult, Study
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.interface import MarketData
from app.repositories.telegram_messages import load_messages
from app.services.server_clock import ServerClock
from app.services.signal_service import SignalService
from app.services.telegram_book import TelegramBook

log = logging.getLogger(__name__)

INTERVAL = 2.0
EVERY = 3 * 3600.0
PROFILE_EVERY = 3600.0
DOWNLOADING_RETRY = 60.0
ERROR_RETRY = 300.0

MAX_BARS = 300_000  # o las que deje leer el terminal
MIN_BARS = 2000  # con menos, el terminal aún está descargando el historial
PROFILE_M1 = 60_000


@dataclass(frozen=True, slots=True)
class FibonacciStudy:
    """Por temporalidad, cómo habría ido entrar en cada retroceso. `computed_at`: hora en la que se calculó."""

    timeframes: Mapping[str, Study]
    computed_at: int


@dataclass(frozen=True, slots=True)
class BacktestState:
    """`symbols`: solo los ya calculados; `ready`: lo están todos."""

    ready: bool
    symbols: Mapping[str, list[StrategyResult]]
    channels: list[StrategyResult]


class BacktestService:
    """`books`: por símbolo, el principal primero. `require_profitable`: no operar los canales que no son rentables."""

    def __init__(
        self,
        books: Mapping[str, SignalService],
        telegram: TelegramBook,
        market: MarketData,
        server_clock: ServerClock,
        messages_path: Path,
        *,
        require_profitable: bool = False,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.require_profitable = require_profitable
        self.profile: Profile | None = None
        self.study: FibonacciStudy | None = None
        self._books, self._telegram, self._market, self._server_clock = books, telegram, market, server_clock
        self._messages_path, self._clock = messages_path, clock
        self._main = next(iter(books))
        self._results: dict[str, dict[tuple[str, str], StrategyResult]] = {}
        self._channels: dict[str, StrategyResult] | None = None
        self._next_at: dict[str, float] = {}
        self._lots: dict[str, float] = {}  # con el que se calculó cada símbolo
        self._next_profile_at = 0.0

    # ---------- Resultados ----------

    def results(self, symbol: str) -> Mapping[tuple[str, str], StrategyResult] | None:
        """Por estrategia y temporalidad. None si aún no se ha calculado."""
        return self._results.get(symbol)

    def channel_reason(self, channel: str) -> str | None:
        """Motivo para no operar un canal, o None."""
        if not self.require_profitable:
            return None
        if self._channels is None:
            return "aún se está calculando el backtest con Monte Carlo de los canales"
        name = backtest.channel_name(channel)
        return backtest.gate_reason(self._channels.get(name), f"el canal {name}", "rentable")

    def state(self) -> BacktestState:
        return BacktestState(
            ready=len(self._results) == len(self._books),
            symbols={symbol: list(results.values()) for symbol, results in self._results.items()},
            channels=list((self._channels or {}).values()),
        )

    # ---------- Cálculo ----------

    async def run(self) -> None:
        while True:
            await self.refresh_due()
            await asyncio.sleep(INTERVAL)

    async def refresh_due(self) -> None:
        """Calcula lo que toque: cada cierto tiempo y, el backtest, también al cambiar el lotaje."""
        if self._clock() >= self._next_profile_at:
            self._next_profile_at = self._clock() + PROFILE_EVERY
            await self._try("el perfil de Telegram", self._refresh_profile)
        for symbol, book in self._books.items():
            if self._clock() < self._next_at.get(symbol, 0) and self._lots.get(symbol) == book.lot:
                continue
            self._lots[symbol] = book.lot
            self._next_at[symbol] = self._clock() + ERROR_RETRY
            complete = await self._try(f"el backtest de {symbol}", partial(self._refresh, book))
            if complete is not None:
                self._next_at[symbol] = self._clock() + (EVERY if complete else DOWNLOADING_RETRY)

    @staticmethod
    async def _try[T](what: str, work: Callable[[], Awaitable[T]]) -> T | None:
        try:
            return await work()
        except BrokerConnectionError as error:
            log.warning("No se pudo calcular %s: %s", what, error)
        except Exception:
            log.exception("Error al calcular %s", what)
        return None

    async def _refresh(self, book: SignalService) -> bool:
        """False si el terminal aún no tiene el historial."""
        is_main, lot, spec = book.symbol == self._main, book.lot, book.spec
        uses_m1 = is_main or ict.applies(spec.name)
        m5 = await self._closed_bars(spec.name, "M5", MAX_BARS)
        m1 = await self._closed_bars(spec.name, "M1", MAX_BARS) if uses_m1 else []
        if len(m5) < MIN_BARS or (uses_m1 and len(m1) < MIN_BARS):
            return False
        results = await asyncio.to_thread(
            backtest.run_symbol, m5, spec.point, spec.contract_size, lot, spec.volume_min, spec.volume_step
        )
        if ict.applies(spec.name):
            offset = await self._server_clock.offset_of(spec.name)
            results.append(await asyncio.to_thread(backtest.run_ict, m1, spec.point, spec.contract_size, lot, offset))
        if strategies := youtube.for_symbol(spec.name):
            offset = await self._server_clock.offset_of(spec.name)
            for strategy in strategies:
                result = await asyncio.to_thread(
                    backtest.run_strategy, strategy, m5, spec.point, spec.contract_size, lot, offset
                )
                results.append(result)
        self._results[book.symbol] = {(r["setup"], r["tf"]): r for r in results}
        good = [f"{r['name']} {r['tf']}" for r in results if r["verdict"] == "rentable"]
        log.info("Backtest con Monte Carlo de %s: rentables %s", book.symbol, ", ".join(good) or "ninguna")
        if is_main:
            offset = await self._server_clock.offset_of(spec.name)
            signals = await self._channel_signals()
            channels = await asyncio.to_thread(
                backtest.run_telegram, signals, m1, spec.point, spec.contract_size, lot, offset
            )
            self._channels = {r["name"]: r for r in channels}
            timeframes = await asyncio.to_thread(_study, m5, spec.point)
            self.study = FibonacciStudy(timeframes, int(self._clock()))
        return True

    async def _refresh_profile(self) -> None:
        spec = self._books[self._main].spec
        offset = await self._server_clock.offset_of(spec.name)
        m1 = await self._closed_bars(spec.name, "M1", PROFILE_M1)
        m5 = await self._closed_bars(spec.name, "M5", PROFILE_M1 // 5 + 299)
        m15 = await self._closed_bars(spec.name, "M15", PROFILE_M1 // 15 + 299)
        signals = await self._channel_signals()
        self.profile = await asyncio.to_thread(telegram_profile.build, signals, m1, m5, m15, spec.point, offset)
        self._telegram.advantage = telegram_lifecycle.advantage(self.profile)
        log.info("Perfil de Telegram: %s señales, TP1 %s", self.profile["matched"], self.profile["tp1_rate"])

    async def _channel_signals(self) -> list[ChannelSignal]:
        """Las de los mensajes exportados al iniciar sesión y las recibidas después."""
        return await asyncio.to_thread(_channel_signals, self._messages_path, self._telegram.all_trades())

    async def _closed_bars(self, symbol: str, timeframe: str, count: int) -> list[Bar]:
        return (await self._market.bars_history(symbol, timeframe, count + 1))[:-1]


def _channel_signals(messages: Path, trades: Sequence[TelegramTrade]) -> list[ChannelSignal]:
    received: list[ReceivedSignal] = [
        {"posted": t.posted, "side": t.side, "zone": t.zone, "sl": t.sl, "tps": t.tps, "channel": t.channel}
        for t in trades
    ]
    return telegram_profile.signals_from_messages(load_messages(messages)) + telegram_profile.signals_from_book(
        received
    )


def _study(m5: Sequence[Bar], point: float) -> dict[str, Study]:
    """En las temporalidades de los agentes, con velas de M5, como el backtest."""
    bars = {tf: backtest.aggregate(m5, TIMEFRAME_SECONDS[tf])[:-1] for tf in patterns.TIMEFRAMES}
    return levels.study_all(bars, point)
