"""El único módulo que envía órdenes: abrir, cerrar, cerrar una parte y mover el SL y el TP.

- Van de una en una (`_lock`), y el estado de la señal se comprueba con el candado tomado: dos peticiones iguales dan
  una sola orden.
- Ninguna se repite sola. Antes de abrir o de cerrar una parte se guarda que se va a hacer. Si la respuesta se pierde,
  o el programa se cierra, queda apuntado y se aclara mirando MetaTrader: la apertura en `settle_openings` y el parcial
  con los lotes de la posición (`SignalService.settle_partial`).
- Un cierre completo y un cambio de SL/TP no necesitan apunte: su resultado es el estado de la posición.
- Cancelar a quien espera no cancela la orden ni su registro (`_protected`).
"""

import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import Coroutine, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.domain import exits, lifecycle, lots, manual
from app.domain.broker import ClosedStatus, Fill, OpenStatus, Position, PositionStatus, SymbolSpec
from app.domain.models import AgentName, Side, Signal, TelegramTrade
from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError, OrderRejectedError
from app.repositories.broker.interface import MarketData, Trading
from app.repositories.odds import OddsRepository
from app.services.errors import NotAllowedError
from app.services.signal_service import SignalService
from app.services.telegram_book import TelegramBook
from app.services.trade_book import TradeBook

log = logging.getLogger(__name__)

BROKER_ERRORS = (OrderRejectedError, OrderOutcomeUnknownError, BrokerConnectionError)
_NOT_SENT = (NotAllowedError, OrderRejectedError, BrokerConnectionError)  # la orden no entró

CloseGroup = Literal["all", "profit", "loss"]
_GROUP_NAMES: dict[CloseGroup, str] = {"all": "todas", "profit": "rentables", "loss": "no rentables"}
_ALREADY_CLOSED = "Esta operación ya está cerrada."
_OTHER_IN_DOUBT = "Hay otra orden sin confirmar en este símbolo: espera a que se compruebe en MetaTrader."


@dataclass(frozen=True, slots=True)
class OrderFailure:
    tickets: list[int]
    message: str


@dataclass(frozen=True, slots=True)
class GroupResult:
    """`pnl`: el de las cerradas; `gone`: las que tocaron su SL o su TP justo antes."""

    closed: int
    pnl: float
    gone: int
    failures: list[OrderFailure]


class OrderService:
    """`books`: todos los que llevan operaciones, también el de Telegram."""

    def __init__(
        self,
        trading: Trading,
        market: MarketData,
        books: Sequence[TradeBook],
        odds: OddsRepository,
    ) -> None:
        self._trading, self._market, self._books, self._odds = trading, market, books, odds
        self._lock = asyncio.Lock()
        self._running: set[asyncio.Task[Any]] = set()

    @property
    def busy(self) -> bool:
        """Hay una orden en curso. Lo de fondo lo deja para la vuelta siguiente, para no hacer esperar al usuario."""
        return self._lock.locked()

    async def finish(self) -> None:
        """Espera a que termine lo que esté en curso. Hay que llamarla antes de cerrar la conexión."""
        await asyncio.gather(*self._running, return_exceptions=True)

    async def _protected[T](self, what: str, work: Coroutine[Any, Any, T]) -> T:
        task = asyncio.create_task(work)
        self._running.add(task)
        task.add_done_callback(self._running.discard)
        start = time.perf_counter()
        task.add_done_callback(lambda _: log.info("%s: %.2f s", what, time.perf_counter() - start))
        return await asyncio.shield(task)

    # ---------- Abrir ----------

    async def open_signal(self, book: SignalService, signal_id: str, agent: AgentName | None = None) -> None:
        """Abre una señal pendiente con el lotaje del símbolo. `agent`: el que la abre, o None si la acepta el
        usuario."""
        what = f"{f'Agente {agent}' if agent else 'Aceptar'} {signal_id}"
        await self._protected(what, self._open_signal(book, signal_id, agent))

    async def _open_signal(self, book: SignalService, signal_id: str, agent: AgentName | None) -> None:
        async with self._lock:
            quote = await self._market.quote(book.spec.name, urgent=True)
            signal = book.get(signal_id)
            _check_can_open(book, signal, agent)
            if quote is None:
                raise OrderRejectedError("MetaTrader 5 no responde: no hay precio del símbolo.")
            book.begin_opening(signal_id, quote.time, agent)
            try:
                fill = await self._trading.open_by_distance(
                    book.spec.name,
                    signal.side,
                    book.lot,
                    # Mismo riesgo y beneficio que la señal, medidos desde el precio real de entrada.
                    abs(signal.entry - signal.sl),
                    abs(signal.tp - signal.entry),
                    lifecycle.order_comment(signal, agent),
                    lifecycle.opener_of(agent),
                )
            except (OrderRejectedError, BrokerConnectionError):
                book.cancel_opening(signal_id)
                raise
            await self._register_fill(book, signal_id, fill, agent)

    async def _register_fill(self, book: SignalService, signal_id: str, fill: Fill, agent: AgentName | None) -> None:
        book.mark_executed(signal_id, fill, agent)
        signal = book.get(signal_id)
        self._odds.record(fill.ticket, signal.prob_open, "estrategia")
        if not book.close_at or not signal.tps:
            return
        choice = min(book.close_at, len(signal.tps))
        try:
            if choice < len(signal.tps):  # en el último ya está
                await self._move_target(book.spec, fill.ticket, signal.side, signal.tps, choice, None)
            book.set_close_at(signal_id, choice, auto=True)
        except (NotAllowedError, *BROKER_ERRORS) as error:
            book.set_note(signal_id, f"No se pudo poner su TP en TP{choice}: {error}")
            log.warning("TP%s: no se pudo en %s: %s", choice, signal_id, error)

    async def open_manual(self, spec: SymbolSpec, side: Side, lot: float, sl: float | None, tp: float | None) -> Fill:
        """Abre a mercado una operación pedida a mano en la página. Sin SL ni TP los pone a 40 pips y 1:1,5 del precio
        de entrada; con uno solo, el otro guarda esa proporción. Queda como abierta por la aplicación y se gestiona
        como las de fuera del programa: sin escalera ni trailing."""
        return await self._protected(f"Abrir a mano {spec.name}", self._open_manual(spec, side, lot, sl, tp))

    async def _open_manual(self, spec: SymbolSpec, side: Side, lot: float, sl: float | None, tp: float | None) -> Fill:
        try:
            volume = lots.normalize(lot, spec)
        except ValueError as error:
            raise NotAllowedError(str(error)) from error
        kind = "Compra" if side == "long" else "Venta"
        comment = f"{kind} a mano"
        async with self._lock:
            if sl is None and tp is None:
                distances = manual.default_distances(spec)
                fill = await self._trading.open_by_distance(spec.name, side, volume, *distances, comment, "app")
            else:
                stop, target = await self._manual_levels(spec, side, sl, tp)
                fill = await self._trading.open_at_levels(spec.name, side, volume, stop, target, comment, opener="app")
        log.info("%s a mano de %s %s: ticket %s", kind, volume, spec.name, fill.ticket)
        return fill

    async def _manual_levels(
        self, spec: SymbolSpec, side: Side, sl: float | None, tp: float | None
    ) -> tuple[float, float]:
        """El SL y el TP escritos; si falta uno, el que guarda 1:1,5 con el otro desde el precio de ahora."""
        if sl is not None and tp is not None:
            return sl, tp
        quote = await self._market.quote(spec.name, urgent=True)
        if quote is None:
            raise OrderRejectedError("MetaTrader 5 no responde: no hay precio del símbolo.")
        price = quote.ask if side == "long" else quote.bid
        if sl is not None:
            return sl, round(manual.target_for(side, price, sl), spec.digits)
        if tp is None:
            raise NotAllowedError("Falta el SL o el TP.")
        return round(manual.stop_for(side, price, tp), spec.digits), tp

    async def open_telegram(self, book: TelegramBook, trade_id: str) -> None:
        """Abre una señal de Telegram en «executing», con sus niveles, si el precio no pasó ya su TP1. Si no entra, la
        omite con el motivo."""
        await self._protected(f"Telegram {trade_id}", self._open_telegram(book, trade_id))

    async def _open_telegram(self, book: TelegramBook, trade_id: str) -> None:
        async with self._lock:
            trade = book.get(trade_id)
            if trade.status != "executing" or trade.opening is not None:
                raise NotAllowedError("Esta señal de Telegram ya se intentó abrir.")
            try:
                fill = await self._send_telegram(book, trade)
            except OrderOutcomeUnknownError:
                raise
            except Exception as error:
                # Un error inesperado después de enviarla la deja en duda.
                if isinstance(error, _NOT_SENT) or book.get(trade_id).opening is None:
                    book.skip(trade_id, str(error) if isinstance(error, _NOT_SENT) else f"error inesperado: {error!r}")
                raise
            self._register_telegram_fill(book, trade_id, fill)
            await self._apply_general_close_at(book, trade_id)

    async def _send_telegram(self, book: TelegramBook, trade: TelegramTrade) -> Fill:
        if book.lost_openings():
            raise NotAllowedError(_OTHER_IN_DOUBT)
        if trade.sl is None or not trade.tps:
            raise NotAllowedError("La señal no trae SL o TP.")
        quote = await self._market.quote(book.spec.name, urgent=True)
        if quote is None:
            raise OrderRejectedError("MetaTrader 5 no responde: no hay precio del símbolo.")
        book.begin_opening(trade.id, quote.time)
        return await self._trading.open_at_levels(
            book.spec.name,
            trade.side,
            book.lot,
            trade.sl,
            trade.tps[-1],
            book.order_comment(trade),
            skip_if_reached=trade.tps[0],
        )

    async def _apply_general_close_at(self, book: TelegramBook, trade_id: str) -> None:
        """Si el botón TP1, TP2 o TP3 del símbolo está puesto, lo aplica también a la recién abierta."""
        trade = book.get(trade_id)
        if not book.close_at or not trade.tps or not trade.ticket:
            return
        choice = min(book.close_at, len(trade.tps))
        try:
            before = await self._move_target(book.spec, trade.ticket, trade.side, trade.tps, choice, None)
            book.set_close_at(trade_id, choice, final_tp=before or None, auto=True)
        except (NotAllowedError, *BROKER_ERRORS) as error:
            book.set_note(trade_id, f"No se pudo poner su TP en TP{choice}: {error}")
            log.warning("TP%s: no se pudo en %s: %s", choice, trade_id, error)

    def _register_telegram_fill(self, book: TelegramBook, trade_id: str, fill: Fill) -> None:
        book.mark_executed(trade_id, fill)
        self._odds.record(fill.ticket, book.get(trade_id).prob_open, "telegram")

    async def settle_openings(self, book: TradeBook) -> bool:
        """Busca en MetaTrader las órdenes de apertura en duda. True si se aclaró alguna."""
        if not book.lost_openings() or self.busy:
            return False
        return await self._protected(f"Órdenes en duda de {book.spec.name}", self._settle_openings(book))

    async def _settle_openings(self, book: TradeBook) -> bool:
        settled = False
        async with self._lock:
            for lost in book.lost_openings():
                fill = await self._trading.find_fill(
                    book.spec.name,
                    lost.side,
                    lost.opener,
                    lost.comment,
                    lost.since,
                    set().union(*(other.known_tickets() for other in self._books)),
                )
                if fill is None:
                    settled |= book.give_up_opening(lost.trade_id)
                    continue
                if isinstance(book, TelegramBook):
                    self._register_telegram_fill(book, lost.trade_id, fill)
                elif isinstance(book, SignalService):
                    await self._register_fill(book, lost.trade_id, fill, lost.agent)
                settled = True
        return settled

    # ---------- Cerrar ----------

    async def close_signal(self, book: TradeBook, signal_id: str) -> None:
        """Cierra a mercado la posición de una señal y registra su resultado."""
        await self._protected(f"Cerrar {signal_id}", self._close_signal(book, signal_id))

    async def _close_signal(self, book: TradeBook, signal_id: str) -> None:
        async with self._lock:
            signal = book.get(signal_id)
            ticket = _open_ticket(book, signal)
            comment = "tg cierre manual" if isinstance(signal, TelegramTrade) else f"bot cierre {signal.timeframe}"
            await self._close(ticket, comment)
            self._register_close(book, signal_id, await self._status(ticket))

    @staticmethod
    def _register_close(book: TradeBook, trade_id: str, status: PositionStatus | None) -> None:
        """Si el cierre aún no está en el historial, lo registra después quien sigue las posiciones."""
        if isinstance(status, ClosedStatus):
            book.update_position(trade_id, status)
        else:
            book.mark_closing(trade_id)

    async def close_position(self, spec: SymbolSpec, ticket: int) -> None:
        """Cierra una posición del símbolo abierta fuera del programa. Si ya no está, no hace nada."""
        await self._protected(f"Cerrar posición #{ticket}", self._close_position(spec, ticket))

    async def _close_position(self, spec: SymbolSpec, ticket: int) -> None:
        async with self._lock:
            if any(p.ticket == ticket for p in await self._positions(spec)):
                await self._close(ticket, "bot cierre manual")

    async def close_group(self, spec: SymbolSpec, group: CloseGroup) -> GroupResult:
        """Cierra las posiciones abiertas del símbolo, las haya abierto quien sea: todas, las que van ganando o el
        resto."""
        name = f"Cerrar {_GROUP_NAMES[group]} de {spec.name}"
        return await self._protected(name, self._close_group(spec, group))

    async def _close_group(self, spec: SymbolSpec, group: CloseGroup) -> GroupResult:
        closed: dict[int, float] = {}
        gone = 0
        failures: dict[str, list[int]] = defaultdict(list)
        async with self._lock:
            owners = {ticket: (book, key) for book in self._books for ticket, key in book.open_tickets().items()}
            for position in sorted(await self._positions(spec), key=lambda p: p.time):
                ticket = position.ticket
                try:
                    profit = await self._profit(position, with_partials=ticket in owners)
                    if group != "all" and (profit > 0) != (group == "profit"):
                        continue
                    if await self._close(ticket, f"bot cerrar {_GROUP_NAMES[group]}"):
                        closed[ticket] = profit
                    else:
                        gone += 1
                except BROKER_ERRORS as error:
                    failures[str(error)].append(ticket)
            for ticket in closed:
                status = await self._status(ticket)
                if isinstance(status, ClosedStatus):
                    closed[ticket] = status.pnl
                if ticket in owners:
                    self._register_close(*owners[ticket], status)
        pnl = round(sum(closed.values()), 2)
        failed = [OrderFailure(tickets, message) for message, tickets in failures.items()]
        log.info("%s: %d cerradas (%.2f), %d ya cerradas, %s", spec.name, len(closed), pnl, gone, failed)
        return GroupResult(len(closed), pnl, gone, failed)

    async def _profit(self, position: Position, *, with_partials: bool) -> float:
        """La ganancia de su tarjeta. En las del programa incluye lo ya cerrado."""
        status = await self._status(position.ticket) if with_partials else None
        return status.profit if isinstance(status, OpenStatus) else position.profit

    async def _positions(self, spec: SymbolSpec) -> list[Position]:
        positions = await self._trading.positions(spec.name, urgent=True)
        if positions is None:
            raise OrderRejectedError("MetaTrader 5 no responde.")
        return positions

    # ---------- Cerrar todo en un TP ----------

    async def set_close_at(self, book: TradeBook, signal_id: str, tp: int | None) -> None:
        """Pone el TP de la posición en el número `tp` de su escalera: MetaTrader la cierra entera al llegar, aunque el
        programa esté apagado. None: vuelve al TP que tenía antes de elegir uno, que el usuario pudo mover; si no, al
        último. Si el precio ya lo pasó, la cierra a mercado."""
        what = f"Cerrar {signal_id} en {_target_name(tp)}"
        await self._protected(what, self._set_close_at(book, signal_id, tp))

    async def _set_close_at(self, book: TradeBook, signal_id: str, tp: int | None) -> None:
        async with self._lock:
            ticket, final_tp = await self._choose_target(book, signal_id, tp)
            book.set_close_at(signal_id, tp, final_tp=final_tp)
            if (status := await self._status(ticket)) is not None:
                book.update_position(signal_id, status)

    async def _set_close_at_auto(self, book: TradeBook, signal_id: str, tp: int | None) -> None:
        async with self._lock:
            _, final_tp = await self._choose_target(book, signal_id, tp)
            book.set_close_at(signal_id, tp, final_tp=final_tp, auto=True)

    async def _choose_target(self, book: TradeBook, trade_id: str, tp: int | None) -> tuple[int, float | None]:
        """Lleva el TP de la posición al número `tp`. Devuelve su ticket y el TP al que se volverá al quitarlo: el que
        tenía al elegir el primero."""
        trade = book.get(trade_id)
        if not trade.ticket or trade.outcome is not None or not trade.tps:
            raise NotAllowedError("Solo se puede en operaciones abiertas con TP1, TP2 y TP3.")
        ticket = _open_ticket(book, trade)
        before = await self._move_target(book.spec, ticket, trade.side, trade.tps, tp, trade.final_tp)
        if tp is None:
            return ticket, None
        return ticket, trade.final_tp if trade.close_at else before or None

    async def close_all_at(self, book: SignalService, tp: int | None) -> list[OrderFailure]:
        """Botón TP1, TP2 o TP3 del símbolo: lo aplica a las abiertas que aún no llegaron a ese TP, también a las de
        Telegram del símbolo. Con None, las que puso el botón vuelven a su TP de antes."""
        trades: list[tuple[TradeBook, Signal | TelegramTrade]] = [(book, s) for s in book.open_signals()]
        for other in self._books:
            if isinstance(other, TelegramBook) and other.spec.name == book.spec.name:
                trades += [(other, trade) for trade in other.open_trades()]
        failures = []
        for owner, trade in trades:
            if not trade.tps or trade.closing:
                continue
            choice = None if tp is None else min(tp, len(trade.tps))
            if not trade.close_at_auto if choice is None else trade.stage >= choice or trade.close_at == choice:
                continue
            try:
                what = f"Cerrar {trade.id} en {_target_name(choice)}"
                await self._protected(what, self._set_close_at_auto(owner, trade.id, choice))
            except (NotAllowedError, *BROKER_ERRORS) as error:
                failures.append(OrderFailure([trade.ticket or 0], str(error)))
        return failures

    async def _move_target(
        self,
        spec: SymbolSpec,
        ticket: int,
        side: Side,
        tps: Sequence[float],
        choice: int | None,
        back_to: float | None,
    ) -> float:
        """Lleva el TP al número `choice` de `tps` o, con None, a `back_to` o al último. Devuelve el TP que tenía."""
        if choice is not None and not 1 <= choice <= min(3, len(tps)):
            raise NotAllowedError("Elige TP1, TP2 o TP3.")
        status = await self._trading.position_status(ticket, urgent=True)
        if not isinstance(status, OpenStatus):
            raise NotAllowedError(_ALREADY_CLOSED)
        target = tps[choice - 1] if choice else back_to or tps[-1]
        quote = await self._market.quote(spec.name, urgent=True)
        if quote and exits.reached(side, (target,), 0, quote.bid, quote.ask):
            await self._close(ticket, f"TP{choice} cierre" if choice else "TP cierre")
        else:
            await self._modify(spec, ticket, status.sl, target)
        return status.tp

    # ---------- SL y TP arrastrados en la gráfica ----------

    async def move_levels(self, book: TradeBook, trade_id: str, sl: float | None, tp: float | None) -> None:
        """Lleva el SL o el TP de una operación del programa a otro precio. None: el que tenga. Un TP movido a mano pasa
        a ser el último: quita «Cerrar todo en» y es al que se vuelve al quitarlo después."""
        await self._protected(f"SL/TP de {trade_id}", self._move_levels(book, trade_id, sl, tp))

    async def _move_levels(self, book: TradeBook, trade_id: str, sl: float | None, tp: float | None) -> None:
        async with self._lock:
            trade = book.get(trade_id)
            ticket = _open_ticket(book, trade)
            await self._set_levels(book.spec, ticket, trade.side, sl, tp)
            if tp is not None and (trade.close_at or trade.final_tp):
                book.set_close_at(trade_id, None)
            if (status := await self._status(ticket)) is not None:
                book.update_position(trade_id, status)

    async def move_position_levels(self, spec: SymbolSpec, ticket: int, sl: float | None, tp: float | None) -> None:
        """Lo mismo con una posición del símbolo abierta fuera del programa."""
        await self._protected(f"SL/TP de #{ticket}", self._move_position_levels(spec, ticket, sl, tp))

    async def _move_position_levels(self, spec: SymbolSpec, ticket: int, sl: float | None, tp: float | None) -> None:
        async with self._lock:
            position = next((p for p in await self._positions(spec) if p.ticket == ticket), None)
            if position is None:
                raise NotAllowedError(_ALREADY_CLOSED)
            await self._set_levels(spec, ticket, position.side, sl, tp)

    async def _set_levels(self, spec: SymbolSpec, ticket: int, side: Side, sl: float | None, tp: float | None) -> None:
        if sl is None and tp is None:
            raise NotAllowedError("Falta el precio del SL o del TP.")
        status = await self._trading.position_status(ticket, urgent=True)
        if not isinstance(status, OpenStatus):
            raise NotAllowedError(_ALREADY_CLOSED)
        quote = await self._market.quote(spec.name, urgent=True)
        if quote is None:
            raise OrderRejectedError("MetaTrader 5 no responde: no hay precio del símbolo.")
        new_sl = status.sl if sl is None else round(sl, spec.digits)
        new_tp = status.tp if tp is None else round(tp, spec.digits)
        price = quote.bid if side == "long" else quote.ask
        problem = exits.level_problem(
            side, price, new_sl if sl is not None else None, new_tp if tp is not None else None
        )
        if problem:
            raise NotAllowedError(problem)
        await self._modify(spec, ticket, new_sl, new_tp)

    # ---------- Escalera y trailing: los decide `exit_manager` ----------

    async def close_part(self, book: SignalService, signal_id: str, tp: int, volume: float, held: float) -> bool:
        """Cierra `volume` de los `held` lotes abiertos por haber tocado el TP número `tp`, y guarda que está hecho.
        False si la posición ya no estaba abierta."""
        what = f"Parcial de TP{tp} de {signal_id}"
        return await self._protected(what, self._close_part(book, signal_id, tp, volume, held))

    async def _close_part(self, book: SignalService, signal_id: str, tp: int, volume: float, held: float) -> bool:
        async with self._lock:
            ticket = _open_ticket(book, book.get(signal_id))
            book.begin_partial(signal_id, tp, volume, held)
            try:
                still_open = await self._trading.close_position(ticket, f"TP{tp} parcial", volume)
            except (OrderRejectedError, BrokerConnectionError):
                book.cancel_partial(signal_id)
                raise
            book.reach(signal_id, tp)
            return still_open

    async def move_stop(self, book: TradeBook, signal_id: str, sl: float, tp: float) -> bool:
        """Cambia el SL dejando el TP en `tp`. False si la posición ya no estaba abierta."""
        return await self._protected(f"SL de {signal_id}", self._move_stop(book, signal_id, sl, tp))

    async def _move_stop(self, book: TradeBook, signal_id: str, sl: float, tp: float) -> bool:
        async with self._lock:
            return await self._modify(book.spec, _open_ticket(book, book.get(signal_id)), sl, tp)

    async def close_by_trailing(self, book: SignalService, signal_id: str) -> None:
        """El precio ya pasó el SL del trailing: cierra a mercado, como habría hecho el SL."""
        await self._protected(f"Trailing de {signal_id}", self._close_by_trailing(book, signal_id))

    async def _close_by_trailing(self, book: SignalService, signal_id: str) -> None:
        async with self._lock:
            await self._close(_open_ticket(book, book.get(signal_id)), "trailing")

    # ---------- Resultado dudoso de un cierre o de un cambio de niveles ----------

    async def _close(self, ticket: int, comment: str) -> bool:
        """Cierra la posición entera. Sin respuesta, vale si MetaTrader ya la da por cerrada; si no, el error sale y
        quien sigue las posiciones registrará el cierre si llega más tarde."""
        try:
            return await self._trading.close_position(ticket, comment)
        except OrderOutcomeUnknownError:
            if isinstance(await self._status(ticket), ClosedStatus):
                return True
            raise

    async def _modify(self, spec: SymbolSpec, ticket: int, sl: float, tp: float) -> bool:
        """Sin respuesta, vale si la posición ya tiene esos niveles. Repetirlo después no hace daño: son los mismos."""
        try:
            return await self._trading.modify_position(ticket, sl, tp)
        except OrderOutcomeUnknownError:
            status = await self._status(ticket)
            levels = round(sl, spec.digits), round(tp, spec.digits)
            if isinstance(status, OpenStatus) and (status.sl, status.tp) == levels:
                return True
            raise

    async def _status(self, ticket: int) -> PositionStatus | None:
        """None también si no hay conexión: la orden ya se envió y lo demás se registra igual."""
        try:
            return await self._trading.position_status(ticket, urgent=True)
        except BrokerConnectionError:
            return None


def _check_can_open(book: SignalService, signal: Signal, agent: AgentName | None) -> None:
    if lifecycle.in_doubt(signal):
        raise NotAllowedError("No se sabe si la orden de esta señal entró: se está comprobando en MetaTrader.")
    if signal.status != "pending" or signal.ticket:
        raise NotAllowedError("Ya no se puede entrar en esta señal (pasó su momento, tocó su TP/SL o ya se ejecutó).")
    opener = lifecycle.opener_of(agent)
    if any(s.opening and lifecycle.opener_of(s.opening.agent) == opener for s in book.doubtful()):
        # Si entraran las dos no se sabría cuál es de cada señal.
        raise NotAllowedError(_OTHER_IN_DOUBT)


def _open_ticket(book: TradeBook, signal: Signal | TelegramTrade) -> int:
    """El de una posición abierta en este modo y sin un cierre ya enviado."""
    if not signal.ticket or signal.ticket not in book.open_tickets() or signal.closing:
        raise NotAllowedError(_ALREADY_CLOSED)
    return signal.ticket


def _target_name(tp: int | None) -> str:
    return f"TP{tp}" if tp else "el último TP"
