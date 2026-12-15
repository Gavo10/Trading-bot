"""Señales de Telegram y sus operaciones: las guarda y aplica lo que les pasa. Las reglas están en
`domain.telegram_lifecycle`.

Todo es síncrono y se usa desde el bucle de eventos, como `signal_service`. Los canales son de oro: se opera el símbolo
principal, con su lotaje.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import replace

from app.domain import telegram_lifecycle as lifecycle
from app.domain.broker import ClosedStatus, Fill, LostOpening, PositionStatus, SymbolSpec
from app.domain.lifecycle import DOUBT_SECONDS
from app.domain.models import VISIBLE_TRADES, ChannelMessage, OpenAttempt, TelegramTrade
from app.domain.telegram_channels import order_comment
from app.domain.telegram_parser import Announcement, InvalidSignal, OtherSymbol, TargetHit, TelegramSignal, parse
from app.repositories.history_csv import TelegramHistory
from app.repositories.telegram_trades import TelegramTradeRepository
from app.services.errors import NotFoundError
from app.services.signal_service import SignalService

log = logging.getLogger(__name__)

_IN_DOUBT = "Orden enviada: falta que MetaTrader confirme si entró."


class TelegramBook:
    """`main`: el símbolo que se opera; `simulated`: si las órdenes se simulan."""

    def __init__(
        self,
        *,
        main: SignalService,
        simulated: bool,
        repository: TelegramTradeRepository,
        history: TelegramHistory,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.advantage = 0.0  # la de los canales sobre entrar al azar (`telegram_lifecycle.advantage`)
        self._main, self._simulated, self._clock = main, simulated, clock
        self._repository, self._history = repository, history
        self._trades = {trade.id: trade for trade in repository.load()}
        if foreign := [
            t.id for t in self._trades.values() if self._is_foreign(t) and t.status in ("open", "executing")
        ]:
            log.warning("Telegram: hay operaciones del otro modo, que no se gestionan: %s", ", ".join(foreign))
        self._recover_cut_openings()

    @property
    def spec(self) -> SymbolSpec:
        return self._main.spec

    @property
    def lot(self) -> float:
        return self._main.lot

    def _is_foreign(self, trade: TelegramTrade) -> bool:
        """Se abrió, o se intentó, en el otro modo. Los tickets simulados son negativos."""
        if trade.ticket:
            return (trade.ticket < 0) != self._simulated
        return trade.opening is not None and trade.opening.simulated != self._simulated

    def _recover_cut_openings(self) -> None:
        """Una señal que sigue en «executing» sin más datos se cortó al enviarla: es una orden en duda. Se busca desde
        la hora del mensaje, que en UTC nunca va por delante de la de un servidor al este de Londres."""
        cut = [t for t in self._trades.values() if t.status == "executing" and t.opening is None]
        for trade in cut:
            trade.opening = OpenAttempt(int(trade.posted), self._clock(), "telegram", self._simulated)
            trade.note = _IN_DOUBT
            log.warning("Telegram %s: el programa se cerró al enviar su orden. Se busca en MetaTrader", trade.id)
        if cut:
            self._save()

    # ---------- Consultas ----------

    def _find(self, trade_id: str) -> TelegramTrade:
        try:
            return self._trades[trade_id]
        except KeyError as error:
            raise NotFoundError("Esta señal ya no existe.") from error

    def get(self, trade_id: str) -> TelegramTrade:
        return replace(self._find(trade_id))

    def all_trades(self) -> list[TelegramTrade]:
        return [replace(trade) for trade in self._trades.values()]

    def visible(self) -> list[TelegramTrade]:
        """Las que muestra la página, de la más reciente a la más antigua."""
        shown = (
            t
            for t in self._trades.values()
            if t.status in VISIBLE_TRADES and not (t.hidden or t.closing or self._is_foreign(t))
        )
        return [replace(t) for t in sorted(shown, key=lambda t: t.posted, reverse=True)]

    def open_trades(self) -> list[TelegramTrade]:
        """Las que tienen una posición abierta en este modo."""
        return [replace(t) for t in self._trades.values() if t.status == "open" and not self._is_foreign(t)]

    def open_tickets(self) -> dict[int, str]:
        return {t.ticket: t.id for t in self.open_trades() if t.ticket}

    def known_tickets(self) -> set[int]:
        return {t.ticket for t in self._trades.values() if t.ticket}

    def lost_openings(self) -> list[LostOpening]:
        return [
            LostOpening(t.id, t.side, "telegram", self.order_comment(t), t.opening.since, "telegram")
            for t in self._trades.values()
            if t.status == "executing" and t.opening is not None and not self._is_foreign(t)
        ]

    @staticmethod
    def order_comment(trade: TelegramTrade) -> str:
        return order_comment(trade.channel, trade.setup_no)

    # ---------- Mensajes ----------

    def receive(self, message: ChannelMessage, *, enabled: bool) -> str | None:
        """Procesa un mensaje nuevo o editado. Devuelve la señal que hay que abrir, ya guardada como «executing», o
        None. `enabled`: casilla del agente."""
        now, parsed = self._clock(), parse(message.text)
        trade = self._trades.get(f"{message.chat_id}:{message.msg_id}")
        if parsed is None or (trade is not None and trade.status != "waiting"):
            return None
        is_old = now - message.posted > lifecycle.MAX_SIGNAL_AGE
        if trade is None and is_old:  # la edición de un mensaje que no se vio llegar
            return None
        match parsed:
            case TelegramSignal():
                return self._receive_signal(message, parsed, trade, is_old=is_old, enabled=enabled)
            case Announcement() if trade is None:
                self._start(message, parsed, now)
            case InvalidSignal():  # puede ser una errata que corrijan editando
                trade = trade or self._start(message, parsed, now)
                trade.note = f"No se entiende la señal: {parsed.reason}. Se espera una corrección."
            case OtherSymbol() if trade is not None:  # sin aviso previo no se muestra: no es de oro
                self._skip(trade, f"señal de {parsed.symbol} (solo se opera {self._main.symbol})")
            case TargetHit() | Announcement() | OtherSymbol():
                return None
        self._save()
        return None

    def _receive_signal(
        self,
        message: ChannelMessage,
        signal: TelegramSignal,
        trade: TelegramTrade | None,
        *,
        is_old: bool,
        enabled: bool,
    ) -> str | None:
        if trade is None:
            now = self._clock()
            self._finish_notice(message, signal, now)
            trade = self._start(message, signal, now)
        lifecycle.set_levels(trade, signal, message.text)
        if is_old:
            self._skip(trade, "el mensaje tiene más de 15 minutos")
        elif not enabled:
            self._skip(trade, "el agente está desactivado")
        else:
            trade.status = "executing"
            log.info("Telegram %s: señal %s, SL %s, TP %s", trade.id, trade.side, trade.sl, trade.tps)
        self._save()
        return trade.id if trade.status == "executing" else None

    def _start(
        self, message: ChannelMessage, parsed: TelegramSignal | Announcement | InvalidSignal, now: float
    ) -> TelegramTrade:
        trade = lifecycle.create(message, parsed.side, now)
        self._trades[trade.id] = trade
        log.info("Telegram %s (%s): %s de %s", trade.id, trade.channel, parsed.kind, trade.side)
        return trade

    def _finish_notice(self, message: ChannelMessage, signal: TelegramSignal, now: float) -> None:
        """Si el canal avisó antes en otro mensaje, ese aviso ya está completo. Se conserva para que editarlo después
        no abra otra operación."""
        notices = [t for t in self._trades.values() if lifecycle.completes(message, signal.side, t, now)]
        if notices:
            notice = max(notices, key=lambda t: t.msg_id)
            notice.status, notice.reason, notice.decided = "expired", "sus niveles llegaron en otro mensaje", now
            notice.logged = True  # no lleva fila en el CSV

    # ---------- Apertura ----------

    def begin_opening(self, trade_id: str, since: int) -> None:
        """Se va a enviar su orden. Queda en duda hasta saber la respuesta, aunque el programa se cierre."""
        trade = self._find(trade_id)
        trade.opening = OpenAttempt(since, self._clock(), "telegram", self._simulated)
        trade.note = _IN_DOUBT
        self._save()

    def mark_executed(self, trade_id: str, fill: Fill) -> None:
        trade = self._find(trade_id)
        lifecycle.execute(trade, fill, self.advantage, self.spec.digits, self._clock())
        log.info(
            "Telegram %s ejecutada: ticket %s, entrada %s, SL %s, TP %s, probabilidad %s",
            *(trade_id, trade.ticket, trade.entry, trade.cur_sl, trade.cur_tp, trade.prob_open),
        )
        self._save()

    def skip(self, trade_id: str, reason: str) -> None:
        """No se opera: su orden no entró o no se envió."""
        self._skip(self._find(trade_id), reason)
        self._save()

    def give_up_opening(self, trade_id: str) -> bool:
        trade = self._find(trade_id)
        if trade.opening is None or self._clock() - trade.opening.sent < DOUBT_SECONDS:
            return False
        log.warning("Telegram %s: su orden no aparece en MetaTrader", trade_id)
        self.skip(trade_id, "no se encontró su orden en MetaTrader y no se envió otra: compruébalo allí")
        return True

    def _skip(self, trade: TelegramTrade, reason: str) -> None:
        trade.status, trade.reason, trade.decided = "skipped", reason, self._clock()
        trade.opening = trade.note = None
        log.info("Telegram %s (%s): no se opera: %s", trade.id, trade.channel, reason)
        trade.logged = self._history.append(trade)

    # ---------- Posición ----------

    def update_position(self, trade_id: str, status: PositionStatus) -> bool:
        """Aplica el estado real de la posición. True si cambió algo."""
        trade, digits = self._find(trade_id), self.spec.digits
        if trade.status != "open":
            return False
        if isinstance(status, ClosedStatus):
            lifecycle.close(trade, status, digits, self._clock())
            log.info("Telegram %s cerrada: %s, %s (TP tocados: %s)", trade_id, trade.outcome, trade.pnl, trade.stage)
            trade.logged = self._history.append(trade)
            self._save()
            return True
        # Sigue abierta: si se ocultó al enviar el cierre, no entró y tiene que volver a verse.
        must_save = lifecycle.update_levels(trade, status, digits) or trade.closing
        changed = must_save or status.profit != trade.live_pnl
        trade.live_pnl, trade.closing = status.profit, False
        if must_save:
            self._save()
        return changed

    def update_odds(self, trade_id: str, bid: float, ask: float) -> bool:
        trade = self._find(trade_id)
        return trade.status == "open" and lifecycle.update_odds(trade, bid, ask)

    def set_stage(self, trade_id: str, stage: int, sl: float) -> None:
        """Tocó el TP número `stage` y el SL ya está donde manda."""
        trade = self._find(trade_id)
        trade.stage, trade.cur_sl, trade.note = stage, round(sl, self.spec.digits), None
        log.info("Telegram %s: TP%s tocado, SL en %s", trade_id, stage, trade.cur_sl)
        self._save()

    def set_close_at(self, trade_id: str, tp: int | None) -> None:
        """TP en el que se cierra entera; None: el último."""
        self._find(trade_id).close_at = tp
        self._save()

    def set_note(self, trade_id: str, note: str) -> None:
        """Aviso de la tarjeta. Se guarda con el siguiente cambio."""
        self._find(trade_id).note = note

    def mark_closing(self, trade_id: str) -> None:
        """Se envió el cierre y aún no está en el historial: la tarjeta se oculta ya."""
        self._find(trade_id).closing = True
        self._save()

    # ---------- Repaso ----------

    def sweep(self) -> bool:
        """Caduca los avisos sin niveles, oculta las omitidas y reintenta el CSV. True si cambió algo."""
        now, changed = self._clock(), self._write_pending_rows()
        for trade in self._trades.values():
            if trade.status == "waiting" and now - trade.created >= lifecycle.WAIT_SECONDS:
                trade.status, trade.decided = "expired", now
                trade.reason = trade.note or "el aviso no trajo niveles a tiempo"
                trade.logged = self._history.append(trade)
            elif (
                trade.status == "skipped"
                and not trade.hidden
                and now - (trade.decided or 0) >= lifecycle.SHOW_SKIPPED_SECONDS
            ):
                trade.hidden = True
            else:
                continue
            changed = True
        if changed:
            self._save()
        return changed

    def _write_pending_rows(self) -> bool:
        """Las filas que no se pudieron escribir. Al arrancar faltan las que quedaron sin escribir al cerrar."""
        unlogged = [t for t in self._trades.values() if t.status in ("closed", "skipped", "expired") and not t.logged]
        if not self._history.flush() or not unlogged:
            return False
        for trade in unlogged:
            trade.logged = True
        return True

    def _save(self) -> None:
        """El repositorio recorta las terminadas más antiguas: las que devuelve son las que quedan."""
        self._trades = {trade.id: trade for trade in self._repository.save(self._trades.values())}
