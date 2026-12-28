"""Vida de una señal del bot: cómo aparece, cuándo deja de poder abrirse, qué pasa al ejecutarla y cómo termina.

`status` es lo que ve y decide el usuario:
- pending: se puede aceptar o rechazar. Con `opening`, además, su orden está en duda (`in_doubt`);
- missed: ya no se puede entrar; sigue a la vista;
- accepted: se abrió y sigue abierta;
- rejected, declined, archived, dropped: ya no se ve.

`outcome` es cómo terminó. Una señal ejecutada toma el de su posición; las demás se valoran como si se hubieran abierto
con su lotaje, con los parciales, el SL escalonado y el trailing de `exits`: ganada si llegó a TP1 antes que al SL.
"""

from bisect import bisect_right
from collections.abc import Collection, Sequence
from operator import attrgetter

from app.domain import exits, odds, patterns, zones
from app.domain.broker import BotOpener, ClosedStatus, Fill, OpenStatus, SymbolSpec
from app.domain.models import (
    TIMEFRAME_SECONDS,
    AgentName,
    Bar,
    PlannedLevels,
    PriceSeries,
    Setup,
    Signal,
    SignalOutcome,
    SignalZone,
    direction,
)

EXPIRY_BARS = 3  # velas cerradas durante las que se puede entrar
AUTO_REMOVE_SECONDS = 60  # las que nadie abre se quitan solas
DOUBT_SECONDS = 300  # lo que se espera a que aparezca en MetaTrader una orden sin respuesta

_OPENERS: dict[AgentName | None, BotOpener] = {
    "zones": "zones",
    "ict": "ict",
    "caja": "caja",
    "apertura935": "apertura935",
    "rsi_soporte": "rsi_soporte",
    "ema_pullback": "ema_pullback",
    "ema_pivotes": "ema_pivotes",
    "auto": "auto",
}


def in_doubt(signal: Signal) -> bool:
    """Su orden se envió y aún no se sabe si entró."""
    return signal.opening is not None and signal.status == "pending"


def opener_of(agent: AgentName | None) -> BotOpener:
    return _OPENERS.get(agent, "app")


def order_comment(signal: Signal, agent: AgentName | None) -> str:
    """Comentario de la orden. El historial saca de él la estrategia y la temporalidad."""
    zone = f" {signal.zone.tf}>" if signal.zone else " "
    return f"{'agente' if agent else 'bot'} {signal.setup}{zone}{signal.timeframe}"


def create(
    setup: Setup, signal_id: str, symbol: str, timeframe: str, bar_time: int, record: tuple[int, int], digits: int
) -> Signal:
    zone, (wins, samples) = setup.zone, record
    tps = tuple(round(tp, digits) for tp in setup.tps)
    return Signal(
        id=signal_id,
        symbol=symbol,
        timeframe=timeframe,
        setup=setup.setup,
        setup_name=zones.setup_name(zone.kind, zone.tf) if zone else patterns.SETUP_NAMES[setup.setup],
        side=setup.side,
        bar_time=bar_time,
        entry=round(setup.entry, digits),
        sl=round(setup.sl, digits),
        tp=round(setup.tp, digits),
        tps=tps,
        tp1=tps[0],
        confirm=setup.confirm,
        zone=SignalZone(zone.tf, zone.kind, zone.start, round(zone.bottom, digits), round(zone.top, digits))
        if zone
        else None,
        probability=round(wins / samples, 3) if samples else None,
        samples=samples,
    )


# ---------- Sin abrir ----------


def evaluate(signal: Signal, bars: Sequence[Bar], spec: SymbolSpec, lot: float, *, full_history: bool) -> bool:
    """Revisa una señal con las velas `bars`, la última en formación. True si cambió.

    Con `full_history` están todas desde la señal: solo así se sabe cómo termina la escalera. `lot` vale para las
    señales antiguas, que no guardaban el suyo. Mientras su orden esté en duda no se toca."""
    later = bars[bisect_right(bars, signal.bar_time, key=attrgetter("time")) :]
    if in_doubt(signal) or not later:
        return False
    changed = False
    if signal.outcome is None and not signal.ticket:
        if signal.tps is None:
            changed = _value_single_target(signal, later, spec, lot, full_history=full_history)
        elif full_history:
            changed = _value_ladder(signal, bars[:-1], spec, lot)
    if signal.status == "pending" and _entry_is_over(signal, later, spec.point):
        signal.status = "missed"
        changed = True
    return changed


def _entry_is_over(signal: Signal, later: Sequence[Bar], point: float) -> bool:
    """Ya se sabe cómo terminó, pasaron EXPIRY_BARS velas o el precio tocó TP1 o el SL."""
    deadline = signal.bar_time + (EXPIRY_BARS + 1) * TIMEFRAME_SECONDS[signal.timeframe]
    if signal.outcome is not None or later[-1].time >= deadline:
        return True
    if not signal.tps:
        return False
    return patterns.outcome(signal.side, signal.sl, signal.tps[0], later, point)[0] is not None


def _value_ladder(signal: Signal, closed: Sequence[Bar], spec: SymbolSpec, lot: float) -> bool:
    after = bisect_right(closed, signal.bar_time, key=attrgetter("time"))
    if not signal.tps or not after or closed[after - 1].time != signal.bar_time:
        return False
    later, lot = closed[after : after + patterns.HORIZON], signal.lot or lot
    result = exits.simulate(
        PriceSeries.from_bars(later, spec.point),
        0,
        exits.Ladder(signal.side, signal.entry, signal.sl, signal.tps),
        exits.shares_of(signal.setup, lot, spec.volume_min, spec.volume_step, len(signal.tps)),
        patterns.HORIZON,
        None if exits.whole_until_last(signal.setup) else exits.trail_distance(signal.entry, signal.tps[0]),
    )
    if result is None:
        return False
    outcome: SignalOutcome = "won" if result.stage else "lost" if result.reason == "sl" else "no_result"
    # Precio de salida equivalente: el que daría ese resultado cerrando todo el lotaje a la vez.
    exit_price = signal.entry + direction(signal.side) * result.profit
    _finish(signal, outcome, later[result.last_bar].time, round(exit_price, spec.digits))
    signal.pnl = round(result.profit * spec.contract_size * lot, 2)
    signal.stage = result.stage
    return True


def _value_single_target(
    signal: Signal, later: Sequence[Bar], spec: SymbolSpec, lot: float, *, full_history: bool
) -> bool:
    """Señales anteriores a la escalera: todo se cierra en el TP o en el SL."""
    window = later[: patterns.HORIZON] if full_history else later
    result, when = patterns.outcome(signal.side, signal.sl, signal.tp, window, spec.point)
    if result is not None:
        _finish(signal, result, when, signal.tp if result == "won" else signal.sl)
    elif full_history and len(later) > patterns.HORIZON:
        last = window[-1]
        exit_price = last.close + (0.0 if signal.side == "long" else last.spread * spec.point)
        _finish(signal, "no_result", last.time, round(exit_price, spec.digits))
    else:
        return False
    complete_result(signal, spec.contract_size, lot)
    return True


def _finish(signal: Signal, outcome: SignalOutcome, when: int | None, exit_price: float) -> None:
    signal.outcome, signal.outcome_time, signal.exit_price = outcome, when, exit_price


def complete_result(signal: Signal, contract_size: float, lot: float) -> None:
    """Pone el lotaje, la salida y el resultado que falten a una señal terminada."""
    if signal.lot is None:
        signal.lot = lot
    if signal.exit_price is None:
        signal.exit_price = {"won": signal.tp, "lost": signal.sl}.get(signal.outcome or "", signal.entry)
    if signal.pnl is None:
        move = direction(signal.side) * (signal.exit_price - signal.entry)
        signal.pnl = round(move * contract_size * signal.lot, 2)


def agent_can_take(signal: Signal, setups: Collection[str] | None, since: float, agent: AgentName) -> bool:
    """Un agente intenta una vez cada señal que aparezca desde `since`, de las estrategias `setups` (None: todas). Las
    vistas al arrancar no."""
    return (
        signal.status == "pending"
        and not signal.ticket
        and signal.opening is None
        and not signal.initial
        and agent not in signal.agent_tried
        and (setups is None or signal.setup in setups)
        and (signal.created or 0) >= since
    )


def auto_removed(signal: Signal, now: float) -> bool:
    """Quita de la vista una operación cerrada o una señal que nadie abrió en AUTO_REMOVE_SECONDS. Una con la orden sin
    aclarar se queda hasta que el usuario la decline."""
    if signal.status == "accepted" and signal.outcome is not None:
        signal.status = "archived"
        return True
    unopened = signal.status in ("pending", "missed") and signal.opening is None
    if unopened and now - (signal.created or 0) >= AUTO_REMOVE_SECONDS:
        signal.status = "declined"
        return True
    return False


# ---------- Abierta ----------


def execute(signal: Signal, fill: Fill, agent: AgentName | None, spec: SymbolSpec) -> None:
    """Desde aquí sus niveles y su lotaje son los de la posición. La escalera se desplaza con su TP."""
    digits, moved = spec.digits, fill.entry - signal.entry
    signal.planned = PlannedLevels(signal.entry, signal.sl, signal.tp)
    if signal.tps:
        shift = fill.tp - signal.tp if fill.tp else moved
        signal.tps = tuple(round(tp + shift, digits) for tp in signal.tps)
        signal.tp1 = signal.tps[0]
        count = len(signal.tps)
        whole = exits.whole_until_last(signal.setup)
        signal.parts = (
            (*[0.0] * (count - 1), fill.volume)
            if whole
            else tuple(exits.parts(fill.volume, spec.volume_min, spec.volume_step, count))
        )
        signal.stage = 0
    signal.status, signal.ticket, signal.agent = "accepted", fill.ticket, agent
    signal.opening = signal.note = None
    signal.entry, signal.lot = round(fill.entry, digits), fill.volume
    # Una posición que se encuentra ya cerrada no trae niveles.
    signal.sl, signal.tp = round(fill.sl or signal.sl + moved, digits), round(fill.tp or signal.tp + moved, digits)
    signal.open_time = fill.time - fill.time % TIMEFRAME_SECONDS[signal.timeframe]
    signal.live_pnl = 0.0
    at_open = odds.geometric(
        signal.side, signal.entry, signal.entry, signal.sl, signal.tps[0] if signal.tps else signal.tp
    )
    signal.prob_edge = odds.edge(signal.probability, at_open)
    update_odds(signal, signal.entry, signal.entry)
    signal.prob_open = signal.prob_live


def update_odds(signal: Signal, bid: float, ask: float) -> bool:
    """Probabilidad de éxito con el precio actual. True si cambió."""
    before = signal.prob_live, signal.prob_target
    signal.prob_live, signal.prob_target = odds.live(
        signal.side, bid, ask, signal.sl, signal.tps, signal.stage, signal.tp, signal.prob_edge or 0.0
    )
    return before != (signal.prob_live, signal.prob_target)


def update_levels(signal: Signal, status: OpenStatus, digits: int) -> bool:
    """SL y TP de la posición, que se pueden mover desde otro sitio. True si cambiaron."""
    before = signal.sl, signal.tp
    signal.sl, signal.tp = round(status.sl, digits) or signal.sl, round(status.tp, digits) or signal.tp
    return before != (signal.sl, signal.tp)


def close(signal: Signal, status: ClosedStatus, digits: int) -> None:
    _finish(signal, status.outcome, status.time, round(status.exit_price, digits))
    signal.status, signal.pnl, signal.live_pnl = "archived", status.pnl, None
    signal.partial, signal.stop_pending = None, False
