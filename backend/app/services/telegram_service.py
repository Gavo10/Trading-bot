"""Agente de Telegram: opera las señales que llegan de los canales y sube su SL al tocar cada TP."""

import asyncio
import logging
import time
from collections.abc import Callable

from app.domain import exits
from app.domain.broker import OpenStatus, Quote
from app.domain.models import ChannelMessage, TelegramTrade
from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError
from app.repositories.broker.interface import AccountReader, MarketData
from app.services.errors import NotAllowedError
from app.services.exit_manager import RETRY_SECONDS
from app.services.order_service import BROKER_ERRORS, OrderService
from app.services.telegram_book import TelegramBook

log = logging.getLogger(__name__)

INTERVAL = 1.0  # segundos entre revisiones


class TelegramService:
    """`is_enabled`: casilla del agente; `channel_filter`: motivo para no operar un canal, o None."""

    def __init__(
        self,
        book: TelegramBook,
        orders: OrderService,
        market: MarketData,
        account: AccountReader,
        is_enabled: Callable[[], bool],
        channel_filter: Callable[[str], str | None],
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._book, self._orders, self._market, self._account = book, orders, market, account
        self._is_enabled, self._channel_filter, self._clock = is_enabled, channel_filter, clock
        self._retry_at: dict[str, float] = {}

    # ---------- Mensajes ----------

    async def receive(self, message: ChannelMessage) -> None:
        """Un mensaje nuevo o editado. Abre su señal si la trae completa."""
        trade_id = self._book.receive(message, enabled=self._is_enabled())
        if trade_id is None:
            return
        if reason := self._channel_filter(message.channel):
            self._book.skip(trade_id, reason)
            return
        try:
            await self._orders.open_telegram(self._book, trade_id)
        except OrderOutcomeUnknownError as error:
            log.warning("Telegram %s: no se sabe si entró su orden: %s", trade_id, error)
        except (NotAllowedError, *BROKER_ERRORS) as error:
            log.info("Telegram %s: no se abrió: %s", trade_id, error)

    # ---------- Operaciones abiertas ----------

    async def run(self) -> None:
        while True:
            await self.review()
            await asyncio.sleep(INTERVAL)

    async def review(self) -> None:
        """Una vuelta. Un fallo en una operación no impide seguir las demás."""
        try:
            self._book.sweep()
            await self._orders.settle_openings(self._book)
            trades = self._book.open_trades()
            quote = await self._market.quote(self._book.spec.name) if trades else None
        except BrokerConnectionError as error:
            log.warning("No se pudieron seguir las operaciones de Telegram: %s", error)
            return
        except Exception:
            log.exception("Error al seguir las operaciones de Telegram")
            return
        for trade in trades:
            try:
                await self._follow(trade, quote)
            except BrokerConnectionError as error:
                log.warning("Telegram %s: no se pudo seguir su operación: %s", trade.id, error)
            except Exception:
                log.exception("Error al seguir la operación de Telegram %s", trade.id)

    async def _follow(self, trade: TelegramTrade, quote: Quote | None) -> None:
        """Registra su cierre real, sus niveles y su ganancia, y sube el SL si tocó otro TP."""
        status = await self._account.position_status(trade.ticket) if trade.ticket else None
        if status is None:
            return
        self._book.update_position(trade.id, status)
        if quote is None or not isinstance(status, OpenStatus):
            return
        self._book.update_odds(trade.id, quote.bid, quote.ask)
        stage = exits.reached(trade.side, trade.tps, trade.stage, quote.bid, quote.ask)
        is_waiting = self._orders.busy or self._clock() < self._retry_at.get(trade.id, 0)
        if stage > trade.stage and not is_waiting:
            await self._raise_stop(trade, stage, status)

    async def _raise_stop(self, trade: TelegramTrade, stage: int, status: OpenStatus) -> None:
        """Lleva el SL a donde manda el TP número `stage`. No afloja uno más ajustado ni cambia el TP: los pudo poner el
        usuario."""
        sl = exits.stop_after(trade.entry or 0.0, trade.sl or 0.0, trade.tps, stage)
        if status.sl:
            sl = exits.tighter(trade.side, sl, status.sl)
        try:
            if await self._orders.move_stop(self._book, trade.id, sl, status.tp):
                self._book.set_stage(trade.id, stage, sl)
        except (NotAllowedError, *BROKER_ERRORS) as error:
            self._retry_at[trade.id] = self._clock() + RETRY_SECONDS
            self._book.set_note(trade.id, f"No se pudo mover el SL/TP: {error}")
            log.warning("SL de Telegram %s: %s", trade.id, error)
