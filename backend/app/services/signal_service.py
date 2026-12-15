"""Señales de un símbolo: las guarda y aplica lo que les pasa. Las reglas están en `domain.lifecycle`.

Todo es síncrono y se usa desde el bucle de eventos: entre dos `await` nadie más la modifica, así que no hace falta
ningún candado. Lo que se devuelve son copias.
"""

import logging
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import replace
from typing import Literal

from app.domain import lifecycle, lots, patterns
from app.domain.broker import ClosedStatus, Fill, LostOpening, PositionStatus, SymbolSpec
from app.domain.models import VISIBLE_SIGNALS, AgentName, Bar, OpenAttempt, PartialClose, Setup, Signal, SignalStatus
from app.domain.scanning import Analysis
from app.repositories.history_csv import SignalHistory
from app.repositories.settings import LotRepository
from app.repositories.signals import SignalRepository
from app.services.errors import InvalidLotError, NotAllowedError, NotFoundError

log = logging.getLogger(__name__)

Decision = Literal["reject", "decline", "dismiss"]
_DECISIONS: dict[Decision, tuple[SignalStatus, SignalStatus]] = {  # desde qué estado y a cuál
    "reject": ("pending", "rejected"),
    "decline": ("missed", "declined"),
    "dismiss": ("accepted", "archived"),
}
_LOTS_EPSILON = 1e-9


class SignalService:
    """`symbol`: su nombre en la configuración; `spec.name`, en el broker. `simulated`: si las órdenes se simulan."""

    def __init__(
        self,
        *,
        symbol: str,
        spec: SymbolSpec,
        is_main: bool,
        simulated: bool,
        repository: SignalRepository,
        history: SignalHistory,
        lot_repository: LotRepository,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.symbol, self.spec = symbol, spec
        self.patterns_on = True  # casilla de Pullback, RSI y Ruptura
        self.close_at: int | None = None  # TP en el que se cierran enteras las que se abran (botones TP1, TP2 y TP3)
        self.latest_time = 0  # hora del servidor de la última vela vista
        self._id_prefix = "" if is_main else f"{symbol}-"
        self._simulated = simulated
        self._repository, self._history, self._lots, self._clock = repository, history, lot_repository, clock
        self._last_closed: dict[str, int] = {}
        self.lot = lots.saved_or_default(lot_repository.get(symbol), spec)
        self._signals = {signal.id: signal for signal in repository.load()}
        if foreign := [s.id for s in self._signals.values() if self._is_foreign(s) and s.outcome is None]:
            log.warning(
                "%s: hay operaciones del modo %s que no se gestionan ni se cierran en este: %s",
                symbol,
                "operar" if simulated else "simulado",
                ", ".join(foreign),
            )

    def _is_foreign(self, signal: Signal) -> bool:
        """Se abrió, o se intentó, en el otro modo. Los tickets simulados son negativos."""
        if signal.ticket:
            return (signal.ticket < 0) != self._simulated
        return signal.opening is not None and signal.opening.simulated != self._simulated

    def set_lot(self, value: float) -> None:
        """Lotaje de las señales nuevas y de las que se abran. InvalidLotError si el broker no lo admite."""
        try:
            lot = lots.normalize(value, self.spec)
        except ValueError as error:
            raise InvalidLotError(str(error)) from error
        self._lots.set(self.symbol, lot)
        self.lot = lot
        log.info("Lotaje de %s guardado: %s", self.symbol, lot)

    # ---------- Consultas ----------

    def _find(self, signal_id: str) -> Signal:
        try:
            return self._signals[signal_id]
        except KeyError as error:
            raise NotFoundError("Esta señal ya no existe.") from error

    def get(self, signal_id: str) -> Signal:
        return replace(self._find(signal_id))

    def visible(self) -> list[Signal]:
        """Las que muestra la página, de la más reciente a la más antigua."""
        shown = (
            s
            for s in self._signals.values()
            if s.status in VISIBLE_SIGNALS and not s.closing and not self._is_foreign(s)
        )
        return [replace(s) for s in sorted(shown, key=lambda s: (s.bar_time, s.id), reverse=True)]

    def executed(self) -> list[Signal]:
        """Las que se abrieron, sigan abiertas o no."""
        return [replace(s) for s in self._signals.values() if s.ticket]

    def open_signals(self) -> list[Signal]:
        """Las que tienen una posición abierta en este modo."""
        return [s for s in self.executed() if s.outcome is None and not self._is_foreign(s)]

    def doubtful(self) -> list[Signal]:
        """Las que tienen su orden de apertura sin aclarar en este modo."""
        return [replace(s) for s in self._signals.values() if lifecycle.in_doubt(s) and not self._is_foreign(s)]

    def lost_openings(self) -> list[LostOpening]:
        return [
            LostOpening(
                *(s.id, s.side, lifecycle.opener_of(s.opening.agent)),
                *(lifecycle.order_comment(s, s.opening.agent), s.opening.since, s.opening.agent),
            )
            for s in self.doubtful()
            if s.opening is not None
        ]

    def open_tickets(self) -> dict[int, str]:
        return {s.ticket: s.id for s in self.open_signals() if s.ticket}

    def known_tickets(self) -> set[int]:
        return {s.ticket for s in self._signals.values() if s.ticket}

    # ---------- Velas ----------

    def needs_analysis(self, timeframe: str, closed_time: int) -> bool:
        """Se cerró una vela desde la última revisión completa."""
        return self._last_closed.get(timeframe) != closed_time

    def on_closed_bars(self, timeframe: str, bars: Sequence[Bar], analysis: Analysis) -> bool:
        """Añade las señales nuevas y revisa las demás. `bars` termina en la vela que se forma; `analysis` es el de las
        cerradas. True si cambió algo. Al arrancar solo se miran las señales de la última vela cerrada."""
        closed, previous = bars[:-1], self._last_closed.get(timeframe)
        self.latest_time = max(self.latest_time, bars[-1].time)
        changed = False
        for i in sorted(analysis.found):
            is_new = i == len(closed) - 1 if previous is None else closed[i].time > previous
            if is_new and i >= patterns.WARMUP:
                for setup in analysis.found[i]:
                    changed |= self._add(timeframe, closed[i], setup, analysis, initial=previous is None)
        self._last_closed[timeframe] = closed[-1].time
        return self._evaluate(timeframe, bars, full_history=True, changed=changed)

    def on_tick(self, timeframe: str, recent: Sequence[Bar]) -> bool:
        """Entre cierres de vela: la que se forma puede haber tocado el TP o el SL."""
        self.latest_time = max(self.latest_time, recent[-1].time)
        return self._evaluate(timeframe, recent, full_history=False)

    def _add(self, timeframe: str, bar: Bar, setup: Setup, analysis: Analysis, *, initial: bool) -> bool:
        signal_id = f"{self._id_prefix}{timeframe}-{bar.time}-{setup.setup}-{setup.side}"
        is_off = setup.setup in patterns.PATTERNS and not self.patterns_on
        if is_off or signal_id in self._signals:
            return False
        record = analysis.record.get((setup.setup, setup.side), (0, 0))
        signal = lifecycle.create(setup, signal_id, self.symbol, timeframe, bar.time, record, self.spec.digits)
        self._signals[signal_id] = replace(signal, initial=initial, lot=self.lot, created=self._clock())
        return True

    def _evaluate(self, timeframe: str, bars: Sequence[Bar], *, full_history: bool, changed: bool = False) -> bool:
        """`changed`: ya hay algo que guardar."""
        for signal in self._signals.values():
            if signal.timeframe == timeframe and (signal.outcome is None or signal.status == "pending"):
                changed |= lifecycle.evaluate(signal, bars, self.spec, self.lot, full_history=full_history)
        changed |= self._log_results()
        if changed:
            self._save()
        return changed

    # ---------- Decisiones ----------

    def decide(self, signal_id: str, decision: Decision) -> None:
        signal, (allowed, status) = self._find(signal_id), _DECISIONS[decision]
        if lifecycle.in_doubt(signal):
            raise NotAllowedError("Aún no se sabe si la orden de esta señal entró en MetaTrader.")
        if signal.status != allowed:
            if decision == "reject":
                raise NotAllowedError("Ya no se puede entrar en esta señal (pasó su momento o tocó su TP/SL).")
            raise NotAllowedError("Esta acción ya no aplica a la señal.")
        if decision == "dismiss" and signal.ticket and signal.outcome is None:
            where = "" if self._simulated else " en MetaTrader"
            raise NotAllowedError(f"La posición sigue abierta{where}. Se podrá quitar cuando se cierre.")
        signal.status = status
        log.info("Señal %s: %s", signal_id, status)
        self._save()

    def drop_unexecuted(self, setups: Collection[str]) -> bool:
        """Quita de la lista las señales de esas estrategias que nadie abrió, al apagar su agente."""
        dropped = [
            s
            for s in self._signals.values()
            if s.setup in setups and s.status in ("pending", "missed") and not s.ticket and s.opening is None
        ]
        for signal in dropped:
            signal.status = "dropped"
        if dropped:
            log.info("%s: quitadas %d señales de %s", self.symbol, len(dropped), ", ".join(setups))
            self._save()
        return bool(dropped)

    def sweep(self) -> bool:
        """Quita de la vista las que ya no aplican. Se siguen valorando."""
        now = self._clock()
        removed = [s for s in self._signals.values() if not self._is_foreign(s) and lifecycle.auto_removed(s, now)]
        for signal in removed:
            log.info("Señal %s quitada automáticamente (%s)", signal.id, signal.status)
        if removed:
            self._save()
        return bool(removed)

    def take_for_agent(
        self,
        agent: AgentName,
        setups: Collection[str] | None,
        since: float,
        min_probability: float | None = None,
        min_samples: int = 0,
    ) -> list[str]:
        """Señales que puede abrir ese agente, por orden de aparición. Quedan como intentadas por él. Con
        `min_probability`, solo las de probabilidad mayor."""
        taken = [
            s
            for s in self._signals.values()
            if lifecycle.agent_can_take(s, setups, since, agent)
            and (
                min_probability is None or ((s.probability or 0) > min_probability and (s.samples or 0) >= min_samples)
            )
        ]
        for signal in taken:
            signal.agent_tried = (*signal.agent_tried, agent)
        return [s.id for s in sorted(taken, key=lambda s: s.created or 0)]

    def set_note(self, signal_id: str, note: str) -> None:
        """Aviso de la tarjeta. Se guarda con el siguiente cambio."""
        self._find(signal_id).note = note

    def set_close_at(self, signal_id: str, tp: int | None, *, auto: bool = False) -> None:
        """TP en el que se cierra entera. `auto`: lo puso el botón del símbolo, no el usuario en la tarjeta."""
        signal = self._find(signal_id)
        signal.close_at, signal.close_at_auto = tp, auto and tp is not None
        self._save()

    # ---------- Apertura ----------

    def begin_opening(self, signal_id: str, since: int, agent: AgentName | None) -> None:
        """Se va a enviar su orden. Queda en duda hasta saber la respuesta, aunque el programa se cierre."""
        signal = self._find(signal_id)
        signal.opening = OpenAttempt(since, self._clock(), agent, self._simulated)
        signal.note = "Orden enviada: falta que MetaTrader confirme si entró."
        self._save()

    def cancel_opening(self, signal_id: str) -> None:
        """La orden no entró."""
        signal = self._find(signal_id)
        signal.opening = signal.note = None
        self._save()

    def mark_executed(self, signal_id: str, fill: Fill, agent: AgentName | None) -> None:
        signal = self._find(signal_id)
        lifecycle.execute(signal, fill, agent, self.spec)
        log.info(
            "Señal %s ejecutada%s: ticket %s, entrada %s, SL %s, TP %s, probabilidad %s",
            *(signal_id, f" por el agente {agent}" if agent else "", signal.ticket),
            *(signal.entry, signal.sl, signal.tp, signal.prob_open),
        )
        self._save()

    def give_up_opening(self, signal_id: str) -> bool:
        """La orden en duda no aparece. Pasado DOUBT_SECONDS ya no se busca, pero la señal no se puede volver a abrir y
        sigue a la vista hasta que el usuario la decline. True si ha pasado."""
        signal = self._find(signal_id)
        if signal.opening is None or self._clock() - signal.opening.sent < lifecycle.DOUBT_SECONDS:
            return False
        signal.status = "missed"
        signal.note = "No se encontró su orden en MetaTrader y no se enviará otra: compruébalo allí y pulsa «Declinar»."
        log.warning("Señal %s: su orden no aparece en MetaTrader", signal_id)
        self._save()
        return True

    # ---------- Escalera ----------

    def begin_partial(self, signal_id: str, tp: int, volume: float, held: float) -> None:
        """Se va a enviar el cierre de `volume` de los `held` lotes abiertos."""
        self._find(signal_id).partial = PartialClose(tp, volume, held, self._clock())
        self._save()

    def cancel_partial(self, signal_id: str) -> None:
        """El cierre parcial no entró: se puede volver a intentar."""
        self._find(signal_id).partial = None
        self._save()

    def settle_partial(self, signal_id: str, held: float) -> bool:
        """Decide con los lotes que tiene ahora la posición si entró un parcial sin respuesta: si tiene menos, sí. Si
        tiene los mismos tras DOUBT_SECONDS, no. True si sigue en duda."""
        partial = self._find(signal_id).partial
        if partial is None:
            return False
        if held < partial.held - _LOTS_EPSILON:
            self.reach(signal_id, partial.tp)
        elif self._clock() - partial.sent >= lifecycle.DOUBT_SECONDS:
            self.cancel_partial(signal_id)
        else:
            return True
        return False

    def reach(self, signal_id: str, stage: int) -> None:
        """Tocó el TP número `stage` y su parcial está cerrado, si le tocaba. Falta mover el SL."""
        signal = self._find(signal_id)
        signal.stage, signal.partial, signal.stop_pending = stage, None, True
        self._save()

    def finish_stage(self, signal_id: str, note: str) -> None:
        """El SL ya está donde manda el último TP tocado."""
        signal = self._find(signal_id)
        signal.stop_pending, signal.note = False, note
        self._save()

    # ---------- Posición ----------

    def update_position(self, signal_id: str, status: PositionStatus) -> bool:
        """Aplica el estado real de la posición. True si cambió algo."""
        signal = self._find(signal_id)
        if signal.outcome is not None:
            return False
        if isinstance(status, ClosedStatus):
            lifecycle.close(signal, status, self.spec.digits)
            log.info("Posición %s cerrada: %s, %s", signal.ticket, status.outcome, status.pnl)
            self._log_results()
            self._save()
            return True
        # Sigue abierta: si se ocultó al enviar el cierre, no entró y tiene que volver a verse.
        must_save = lifecycle.update_levels(signal, status, self.spec.digits) or signal.closing
        changed = must_save or status.profit != signal.live_pnl
        signal.live_pnl, signal.closing = status.profit, False
        if must_save:
            self._save()
        return changed

    def update_odds(self, signal_id: str, bid: float, ask: float) -> bool:
        signal = self._find(signal_id)
        return signal.outcome is None and lifecycle.update_odds(signal, bid, ask)

    def mark_closing(self, signal_id: str) -> None:
        """Se envió el cierre y aún no está en el historial: la tarjeta se oculta ya."""
        self._find(signal_id).closing = True
        self._save()

    # ---------- Guardado ----------

    def _log_results(self) -> bool:
        """Pasa al CSV las terminadas que falten. Si no se puede escribir, se reintenta en la siguiente revisión."""
        ready = sorted(
            (s for s in self._signals.values() if s.outcome is not None and not s.logged), key=lambda s: s.bar_time
        )
        for signal in ready:
            lifecycle.complete_result(signal, self.spec.contract_size, self.lot)
        if not ready or not self._history.append(ready):
            return False
        for signal in ready:
            signal.logged = True
        return True

    def _save(self) -> None:
        """El repositorio recorta las terminadas más antiguas: las que devuelve son las que quedan."""
        self._signals = {signal.id: signal for signal in self._repository.save(self._signals.values())}
