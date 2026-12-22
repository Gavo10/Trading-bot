"""Datos en vivo para las páginas abiertas: una sola lectura de MetaTrader, repartida a todas.

Cada página tiene un buzón en el que lo nuevo sustituye a lo que aún no ha recogido. Así, una lenta no frena a las demás
ni acumula datos: al volver recibe lo último. Sin páginas no se lee nada.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, cast

from app.domain.broker import Account, SymbolSpec
from app.domain.models import CHART_TIMEFRAMES, Bar
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.interface import AccountReader, MarketData
from app.services.alerts import Alert, AlertWatcher
from app.services.connection import ConnectionMonitor
from app.services.page_state import PageState, Update
from app.services.server_clock import ServerClock
from app.services.signal_service import SignalService

log = logging.getLogger(__name__)

INTERVAL = 0.25
ACCOUNT_INTERVAL = 2.0
HISTORY_BARS = 500
HISTORY_ATTEMPTS = 20  # vueltas que se espera a que el terminal descargue el historial
DEFAULT_TIMEFRAME = "M15"

_MAX_PENDING_BARS = 500
_MAX_PENDING_ALERTS = 20


@dataclass(frozen=True, slots=True)
class History:
    """Lo primero que recibe una página, también después de recuperar la conexión. `symbols`: de cada uno, su ficha;
    `utc_offset`: horas que el servidor va por delante de UTC."""

    symbol: str
    main: str
    symbols: Mapping[str, SymbolSpec]
    lot: float
    timeframe: str
    bars: list[Bar]
    utc_offset: int


@dataclass(frozen=True, slots=True)
class ConnectionLost:
    """No hay conexión con MetaTrader. Al recuperarla llega otro `History`."""


type FeedEvent = History | Update | ConnectionLost


class Subscription:
    """Buzón de una página. Solo lo lee ella, con `next`."""

    def __init__(self, symbol: str, timeframe: str, alerts: AlertWatcher) -> None:
        self.symbol, self.timeframe, self.alerts = symbol, timeframe, alerts
        self.needs_history = True
        self.failed_attempts = 0
        self._is_lost = False
        self._first: History | ConnectionLost | None = None  # va antes que los cambios
        self._changes: dict[str, Any] = {}
        self._sent: dict[str, Any] = {}
        self._last_bar: Bar | None = None
        self._ready = asyncio.Event()

    async def next(self) -> FeedEvent:
        """Espera a que haya algo nuevo. Los cambios se juntan mientras no se recogen."""
        await self._ready.wait()
        event: FeedEvent
        if self._first is not None:
            event, self._first = self._first, None
        else:
            event, self._changes = cast(Update, self._changes), {}
        if not self._changes:
            self._ready.clear()
        return event

    def _restart(self, first: History | ConnectionLost) -> None:
        self._first, self._changes, self._sent = first, {}, {}
        self._ready.set()

    def lose_connection(self) -> None:
        if not self._is_lost:
            self._restart(ConnectionLost())
        self._is_lost = self.needs_history = True

    def start(self, history: History) -> None:
        self._restart(history)
        self._is_lost = self.needs_history = False
        self.failed_attempts = 0
        self._last_bar = history.bars[-1] if history.bars else None

    def publish(self, update: Update) -> None:
        """Deja en el buzón lo que haya cambiado desde la última vez."""
        for name, value in update.items():
            if name not in self._sent or self._sent[name] != value:
                self._sent[name] = self._changes[name] = value
        if self._changes:
            self._ready.set()

    def publish_bars(self, recent: Sequence[Bar]) -> None:
        """Con las dos últimas velas, para que la anterior quede con su cierre. Si falta alguna en medio, se vuelve a
        empezar por el historial."""
        last = self._last_bar
        if not recent or recent[-1] == last:
            return
        pending = {bar.time: bar for bar in self._changes.get("bars", ())}
        pending |= {bar.time: bar for bar in recent if last is None or bar.time >= last.time}
        if len(pending) > _MAX_PENDING_BARS or (last is not None and recent[0].time > last.time):
            self.needs_history = True
            return
        self._last_bar = recent[-1]
        self._changes["bars"] = list(pending.values())
        self._ready.set()

    def publish_alerts(self, alerts: list[Alert]) -> None:
        if alerts:
            self._changes["alerts"] = [*self._changes.get("alerts", ()), *alerts][-_MAX_PENDING_ALERTS:]
            self._ready.set()


class LiveFeed:
    """`books`: por símbolo, el principal primero."""

    def __init__(
        self,
        market: MarketData,
        account: AccountReader,
        connection: ConnectionMonitor,
        books: Mapping[str, SignalService],
        page: PageState,
        server_clock: ServerClock,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._market, self._reader, self._connection, self._books = market, account, connection, books
        self._page, self._server_clock, self._clock = page, server_clock, clock
        self._main = next(iter(books))
        self._subscriptions: set[Subscription] = set()
        self._wanted = asyncio.Event()
        self._account: Account | None = None
        self._next_account_at = 0.0

    @contextmanager
    def subscribe(self, symbol: str | None = None, timeframe: str = DEFAULT_TIMEFRAME) -> Iterator[Subscription]:
        """Un símbolo o una temporalidad que no existen se cambian por los de por defecto."""
        symbol = symbol.upper() if symbol else self._main
        symbol = symbol if symbol in self._books else self._main
        timeframe = timeframe if timeframe in CHART_TIMEFRAMES else DEFAULT_TIMEFRAME
        watcher = AlertWatcher(symbol, self._main, self._page.signals(), self._page.trades())
        subscription = Subscription(symbol, timeframe, watcher)
        self._subscriptions.add(subscription)
        self._wanted.set()
        try:
            yield subscription
        finally:
            self._subscriptions.discard(subscription)
            if not self._subscriptions:
                self._wanted.clear()

    async def run(self) -> None:
        while True:
            await self._wanted.wait()
            try:
                await self.publish()
            except BrokerConnectionError as error:  # `ConnectionMonitor` lo verá y las páginas lo sabrán
                log.debug("Datos en vivo: %s", error)
            except Exception:
                log.exception("Error al leer los datos en vivo")
            await asyncio.sleep(INTERVAL)

    async def publish(self) -> None:
        """Una lectura para todas las páginas."""
        if not self._connection.status.responds:
            for subscription in self._subscriptions:
                subscription.lose_connection()
            self._next_account_at = 0.0
            return
        await self._refresh_account()
        await self._send_histories()
        charts = {(s.symbol, s.timeframe) for s in self._subscriptions}
        recent = {(s, tf): await self._market.bars(self._books[s].spec.name, tf, 2) for s, tf in charts}
        self._send_updates(recent)

    async def _refresh_account(self) -> None:
        if self._clock() >= self._next_account_at:
            self._account = await self._reader.account() or self._account
            self._next_account_at = self._clock() + ACCOUNT_INTERVAL

    async def _send_histories(self) -> None:
        """A las páginas nuevas y a las que hayan perdido el hilo."""
        waiting = [s for s in self._subscriptions if s.needs_history]
        for symbol, timeframe in {(s.symbol, s.timeframe) for s in waiting}:
            book = self._books[symbol]
            bars = await self._market.bars(book.spec.name, timeframe, HISTORY_BARS)
            offset = await self._server_clock.offset_of(book.spec.name)
            history = History(
                symbol=symbol,
                main=self._main,
                symbols={key: other.spec for key, other in self._books.items()},
                lot=book.lot,
                timeframe=timeframe,
                bars=bars,
                utc_offset=self._server_clock.current_offset(offset),
            )
            for subscription in waiting:
                if (subscription.symbol, subscription.timeframe) != (symbol, timeframe):
                    continue
                if not bars and subscription.failed_attempts < HISTORY_ATTEMPTS:
                    subscription.failed_attempts += 1
                else:
                    subscription.start(history)

    def _send_updates(self, recent: Mapping[tuple[str, str], list[Bar]]) -> None:
        signals, trades = self._page.signals(), self._page.trades()
        common = self._page.common(trades)
        common["broker_connected"] = self._connection.status.connected
        if self._account is not None:
            common["account"] = self._account
        for s in self._subscriptions:
            if s.needs_history or (s.symbol, s.timeframe) not in recent:  # llegó a mitad de la vuelta
                continue
            s.publish_bars(recent[s.symbol, s.timeframe])
            s.publish(
                common | self._page.of_symbol(s.symbol, signals[s.symbol]) | self._page.zones(s.symbol, s.timeframe)
            )
            s.publish_alerts(s.alerts.collect(signals, trades, self._clock()))
