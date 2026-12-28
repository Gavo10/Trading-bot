"""Datos en vivo: `WS /ws`. Los mensajes están descritos en `docs/WEBSOCKET.md`."""

import asyncio
import contextlib
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.api import views
from app.api.dependencies import ServicesDep
from app.api.schemas.stream import (
    Account,
    HistoryMessage,
    LevelsView,
    SignalAlert,
    StatusMessage,
    SymbolName,
    TelegramAlert,
    UpdateMessage,
    WatchView,
    ZonesView,
)
from app.assembly import Services
from app.domain.models import AgentSettings, Signal
from app.domain.zones import ZONE_DAYS
from app.services.alerts import Alert
from app.services.live_feed import DEFAULT_TIMEFRAME, ConnectionLost, FeedEvent, History, Subscription
from app.services.page_state import Update

log = logging.getLogger(__name__)

PAGE_VERSION = 60  # la de `frontend/src/app/notices.tsx`: si no coinciden, la página pide recargar
CONNECTION_LOST = "Se perdió la conexión con MetaTrader 5. Reintentando…"

router = APIRouter()


@router.websocket("/ws")
async def stream(
    socket: WebSocket,
    services: ServicesDep,
    timeframe: str = DEFAULT_TIMEFRAME,
    symbol: str | None = None,
) -> None:
    await socket.accept()
    with services.feed.subscribe(symbol, timeframe) as page:
        messages = PageMessages(services, page)
        tasks = [asyncio.create_task(_send(socket, page, messages)), asyncio.create_task(_until_closed(socket))]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            results = await asyncio.gather(*tasks, return_exceptions=True)
    for error in results:
        if isinstance(error, Exception) and not isinstance(error, WebSocketDisconnect):
            log.error("Error al enviar datos a la página", exc_info=error)
            with contextlib.suppress(RuntimeError):  # la página vuelve a conectar sola
                await socket.close(1011)


async def _send(socket: WebSocket, page: Subscription, messages: "PageMessages") -> None:
    while True:
        message = messages.of(await page.next())
        if message is not None:
            await socket.send_text(message.model_dump_json(exclude_unset=True))


async def _until_closed(socket: WebSocket) -> None:
    """La página no envía nada: solo se escucha para saber cuándo se va."""
    while (await socket.receive())["type"] != "websocket.disconnect":
        pass


class PageMessages:
    """Convierte los datos en vivo de una página en sus mensajes."""

    def __init__(self, services: Services, page: Subscription) -> None:
        self._services, self._page = services, page
        self._known: Update = {}  # lo último de cada cosa: algunos campos de la página juntan dos
        self._sent: dict[str, Any] = {}

    def of(self, event: FeedEvent) -> HistoryMessage | UpdateMessage | StatusMessage | None:
        """None si no hay nada que la página no tenga ya."""
        if isinstance(event, ConnectionLost):
            return StatusMessage(type="status", message=CONNECTION_LOST)
        if isinstance(event, History):
            self._known, self._sent = {}, {}
            return self._history(event)
        self._known = {**self._known, **event}
        found = self._of_symbol(event) | self._of_agents(event)
        changes = {name: view for name, view in found.items() if name not in self._sent or self._sent[name] != view}
        self._sent |= changes
        changes |= self._of_the_moment(event)
        return UpdateMessage(type="update", **changes) if changes else None

    def _history(self, history: History) -> HistoryMessage:
        spec = history.symbols[history.symbol]
        return HistoryMessage(
            type="history",
            version=PAGE_VERSION,
            symbol=spec.name,
            symbol_key=history.symbol,
            main_symbol=history.main,
            symbols=[SymbolName(key=key, name=other.name) for key, other in history.symbols.items()],
            digits=spec.digits,
            lot=views.lot_of(self._services.books[history.symbol]),
            timeframe=history.timeframe,
            bars=views.candles(history.bars),
            utc_offset=history.utc_offset,
        )

    def _of_the_moment(self, event: Update) -> dict[str, Any]:
        """Lo que se envía una vez, aunque sea igual que lo anterior."""
        changes: dict[str, Any] = {}
        if "bars" in event:
            changes["bars"] = views.candles(event["bars"])
        if "alerts" in event:
            changes["alerts"] = [self._alert(alert) for alert in event["alerts"]]
        return changes

    def _alert(self, alert: Alert) -> SignalAlert | TelegramAlert:
        spec = self._services.books[alert.symbol].spec
        extra: dict[str, Any] = {"symbol": alert.symbol, "digits": spec.digits, "ttl": alert.ttl}
        if isinstance(alert.item, Signal):
            return SignalAlert.model_validate({**dict(views.signal_item(alert.item)), **extra, "kind": "signal"})
        return TelegramAlert.model_validate({**dict(views.telegram_item(alert.item)), **extra, "kind": "telegram"})

    def _of_symbol(self, event: Update) -> dict[str, Any]:
        symbol, timeframe = self._page.symbol, self._page.timeframe
        changes: dict[str, Any] = {}
        if "broker_connected" in event:
            changes["broker_connected"] = event["broker_connected"]
        if "account" in event:
            changes["account"] = Account.model_validate(event["account"])
        if "daily" in event:
            changes["daily"] = views.daily_view(event["daily"])
        if "signals" in event:
            changes["signals"] = views.signal_items(event["signals"])
        if "positions" in event:
            changes["positions"] = views.position_items(event["positions"])
        if "zones" in event:
            changes["zones"] = ZonesView(
                symbol=symbol, timeframe=timeframe, days=ZONE_DAYS[timeframe], zones=event["zones"]
            )
        if "watch" in event:
            watch = event["watch"]
            changes["watch"] = WatchView(symbol=symbol, items=watch.items, trends=dict(watch.trends))
        if "levels" in event:
            changes["levels"] = LevelsView(symbol=symbol, timeframes=dict(event["levels"]))
        return changes

    def _of_agents(self, event: Update) -> dict[str, Any]:
        """Las casillas van dentro de los datos de cada agente."""
        if not event.keys() & {"agents", "telegram", "zones_agent", "backtest"}:
            return {}
        known, rules = self._known, self._services.agents.rules
        agents: AgentSettings = known["agents"]
        enabled = agents.enabled
        return {
            "telegram": views.telegram_view(known["telegram"], enabled["telegram"]),
            "auto_agent": views.auto_agent(enabled["auto"], rules),
            "patterns_agent": views.patterns_agent(enabled["patterns"]),
            "zones_agent": views.zones_agent(known["zones_agent"], enabled["zones"], rules),
            "ict_agent": views.ict_agent(self._services.books, enabled["ict"], rules),
            "strategy_agents": views.strategy_agents(self._services.books, enabled, rules),
            "backtest": views.backtest_view(
                known["backtest"], rules, require_telegram=self._services.backtests.require_profitable
            ),
            "close_at_all": agents.close_at_all,
        }
