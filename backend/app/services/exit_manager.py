"""Salida de las posiciones abiertas: parciales y SL escalonado al tocar cada TP, y trailing desde TP1. Las de
YouTube con hora de cierre (las de la apertura de Nueva York) se cierran a mercado a esa hora.

El último TP, o el elegido en «Cerrar todo en», no se gestiona aquí: es el de la posición y la cierra MetaTrader. Un SL
más ajustado, por ejemplo puesto a mano, no se afloja nunca.

Cada parcial se guarda en cuanto entra y solo después se mueve el SL. Si MetaTrader rechaza el SL, queda
`stop_pending` y se reintenta solo eso. Si no se sabe si entró el parcial, el SL se mueve igual y el parcial no se
repite hasta aclararlo.
"""

import logging
import time
from collections.abc import Callable

from app.domain import exits, youtube
from app.domain.broker import OpenStatus, Quote
from app.domain.models import TIMEFRAME_SECONDS, Signal
from app.repositories.broker.interface import AccountReader, MarketData
from app.services.errors import NotAllowedError
from app.services.order_service import BROKER_ERRORS, OrderService
from app.services.signal_service import SignalService

log = logging.getLogger(__name__)

RETRY_SECONDS = 5.0  # espera tras un rechazo
TRAIL_MAX_BARS = 5000  # velas que se leen para el mejor cierre desde la entrada


class ExitManager:
    def __init__(
        self,
        market: MarketData,
        account: AccountReader,
        orders: OrderService,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._market, self._account, self._orders, self._clock = market, account, orders, clock
        self._retry_at: dict[str, float] = {}
        self._trailed: dict[str, int] = {}  # señal -> última vela cerrada con la que se revisó su trailing

    async def manage(self, book: SignalService) -> bool:
        """Revisa las posiciones del símbolo. True si cambió alguna."""
        trades = [s for s in book.open_signals() if s.tps and not s.closing]
        if not trades or self._orders.busy:
            return False
        quote = await self._market.quote(book.spec.name)
        if quote is None:
            return False
        changed = False
        for trade in trades:
            if self._clock() < self._retry_at.get(trade.id, 0):
                continue
            try:
                if await self._past_deadline(book, trade, quote):
                    changed = True
                    continue
                changed |= await self._climb(book, trade, quote)
                if trade.stage >= exits.TRAIL_FROM and not exits.whole_until_last(trade.setup):
                    changed |= await self._trail(book, trade, quote)
            except (NotAllowedError, *BROKER_ERRORS) as error:
                self._retry_at[trade.id] = self._clock() + RETRY_SECONDS
                book.set_note(trade.id, f"No se pudo gestionar el SL/TP: {error}")
                log.warning("Salida de %s: %s", trade.id, error)
                changed = True
        return changed

    async def _past_deadline(self, book: SignalService, trade: Signal, quote: Quote) -> bool:
        """Cierra a mercado la que pasó la hora de cierre de su estrategia. True si la cerró."""
        end = youtube.deadline(trade.setup, trade.bar_time)
        if end is None or quote.time < end:
            return False
        await self._orders.close_signal(book, trade.id)
        book.set_note(trade.id, "Cerrada a las 16:00 de Nueva York, la hora de cierre de su estrategia.")
        log.info("Cierre por hora de %s", trade.id)
        return True

    # ---------- Escalera ----------

    async def _climb(self, book: SignalService, trade: Signal, quote: Quote) -> bool:
        status = await self._open_status(trade)
        if status is None:
            return False
        unsettled = book.settle_partial(trade.id, status.volume)
        failure, closed = None, ""
        if not unsettled:
            failure, closed = await self._close_touched(book, book.get(trade.id), quote, status.volume)
        trade = book.get(trade.id)
        stage = trade.partial.tp if trade.partial else trade.stage
        should_move = trade.stop_pending or trade.partial is not None
        moved = should_move and await self._raise_stop(book, trade, stage, status, closed)
        if failure:
            raise failure
        return moved

    async def _close_touched(
        self, book: SignalService, trade: Signal, quote: Quote, held: float
    ) -> tuple[Exception | None, str]:
        """Cierra la parte de cada TP que se acaba de tocar, en orden. Devuelve el error que lo cortó, para lanzarlo
        después de mover el SL de los ya hechos, y qué se cerró."""
        tps, spec = trade.tps or (), book.spec
        touched = exits.reached(trade.side, tps, trade.stage, quote.bid, quote.ask)
        if touched >= min(trade.close_at or len(tps), len(tps)):
            return None, ""
        closed: list[str] = []
        for tp in range(trade.stage + 1, touched + 1):
            size = exits.partial(trade.parts[tp - 1] if trade.parts else 0, held, spec.volume_min, spec.volume_step)
            if not size:
                book.reach(trade.id, tp)
                continue
            try:
                if not await self._orders.close_part(book, trade.id, tp, size, held):
                    break
            except (NotAllowedError, *BROKER_ERRORS) as error:
                return error, ", ".join(closed)
            held = round(held - size, 8)
            closed.append(f"{size:g} lotes en TP{tp}")
        return None, ", ".join(closed)

    async def _raise_stop(
        self, book: SignalService, trade: Signal, stage: int, status: OpenStatus, closed: str
    ) -> bool:
        """Lleva el SL a donde manda el TP número `stage`. `closed`: parciales de esta vuelta, para el aviso."""
        sl = exits.stop_after(trade.entry, trade.sl, trade.tps or (), stage)
        if status.sl:
            sl = exits.tighter(trade.side, sl, status.sl)
        is_there = round(sl, book.spec.digits) == status.sl
        if is_there and not trade.stop_pending:
            return False
        done = f"se cerraron {closed}" if closed else ""
        if is_there or await self._orders.move_stop(book, trade.id, sl, status.tp):
            where = "la entrada (break even)" if stage == 1 else f"TP{stage - 1}"
            note = f"TP{stage}: {f'{done} y ' if done else ''}el SL está en {where}."
        else:
            note = f"TP{stage}: {f'{done}; ' if done else ''}la posición ya se cerró."
        book.finish_stage(trade.id, note)
        log.info("Escalera de %s: %s", trade.id, note)
        return True

    # ---------- Trailing ----------

    async def _trail(self, book: SignalService, trade: Signal, quote: Quote) -> bool:
        """Al cerrar cada vela de su temporalidad, el SL sigue al mejor cierre desde la entrada."""
        best = await self._best_close(book, trade)
        status = await self._open_status(trade) if best is not None else None
        if best is None or status is None or not trade.tps:
            return False
        stop = exits.next_trail_stop(
            trade.side, trade.entry, trade.tps[0], best, status.sl or trade.sl, book.spec.digits
        )
        if stop is None:
            return False
        digits = book.spec.digits
        if stop >= quote.bid if trade.side == "long" else stop <= quote.ask:
            await self._orders.close_by_trailing(book, trade.id)
            note = f"Trailing: el precio ya pasó el SL del trailing ({stop:.{digits}f}); se cerró a mercado."
        else:
            await self._orders.move_stop(book, trade.id, stop, status.tp)
            note = (
                f"Trailing: SL en {stop:.{digits}f}, a {exits.TRAIL_ATR:g} ATR de {trade.timeframe} del mejor cierre"
                f" ({best:.{digits}f})."
            )
        book.set_note(trade.id, note)
        log.info("%s: %s", trade.id, note)
        return True

    async def _best_close(self, book: SignalService, trade: Signal) -> float | None:
        """Mejor cierre desde la entrada, al Ask en una venta. None si no ha cerrado ninguna vela desde la última
        revisión."""
        name, step = book.spec.name, TIMEFRAME_SECONDS[trade.timeframe]
        recent = await self._market.bars(name, trade.timeframe, 2)
        if len(recent) < 2 or trade.open_time is None or self._trailed.get(trade.id) == recent[-2].time:
            return None
        closed_time = recent[-2].time
        count = min((closed_time - trade.open_time) // step + 2, TRAIL_MAX_BARS)
        bars = await self._market.bars(name, trade.timeframe, count + 1)
        self._trailed[trade.id] = closed_time
        closes = [
            bar.close + (0.0 if trade.side == "long" else bar.spread * book.spec.point)
            for bar in bars[:-1]
            if bar.time >= trade.open_time
        ]
        if not closes:
            return None
        return max(closes) if trade.side == "long" else min(closes)

    async def _open_status(self, trade: Signal) -> OpenStatus | None:
        """None si ya no está abierta: su cierre lo registra quien sigue las posiciones."""
        status = await self._account.position_status(trade.ticket) if trade.ticket else None
        return status if isinstance(status, OpenStatus) else None
