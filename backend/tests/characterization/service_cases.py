"""Situaciones por las que pasan el `server.py` original y los servicios nuevos, con el mismo broker falso.

Cada caso usa un `Desk`: el original lo implementa `generate_services_reference` y el nuevo, `test_services_parity`.
`Recorder` apunta tras cada paso el resultado, las órdenes enviadas y qué campos de qué señales cambiaron.
"""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from app.domain.broker import Quote
from app.domain.models import SIDES, Bar, Side
from app.repositories.broker.errors import OrderOutcomeUnknownError, OrderRejectedError
from tests.characterization import candles
from tests.characterization.candles import H1, H4, M15, M30, MARKETS
from tests.fakes.broker import FakeBroker, Reply
from tests.fakes.market import START

REFERENCES_DIR = Path(__file__).parent / "services_references"
REJECTED = "MetaTrader rechazó el cambio: Invalid stops (código 10016)."
# Los tres primeros y `final_tp` no existen en el original. `closing` se queda puesto en él aunque siga abierta.
IGNORED = ("opening", "partial", "stop_pending", "closing", "final_tp")
OPTIONAL = ("planned", "parts", "prob_edge", "prob_open", "prob_target", "prob_live", "close_at_auto")
LOST_ANSWER = Reply(OrderOutcomeUnknownError("MetaTrader no respondió a tiempo."), executes=True)
NOW = 1_768_400_000.0

type Play = Callable[["Recorder"], Awaitable[None]]


@dataclass
class Clock:
    now: float = NOW

    def __call__(self) -> float:
        return self.now


class Desk(Protocol):
    """Lo que puede hacer el usuario y el bucle de fondo."""

    broker: FakeBroker
    clock: Clock

    async def cycle(self) -> Any: ...
    def accept(self, signal_id: str) -> Coroutine[Any, Any, Any]: ...
    async def close(self, signal_id: str) -> Any: ...
    async def decide(self, signal_id: str, action: Any) -> Any: ...
    async def close_at(self, signal_id: str, tp: int | None) -> Any: ...
    async def close_at_all(self, tp: int | None) -> Any: ...
    async def close_external(self, ticket: int) -> Any: ...
    async def close_group(self, which: Any) -> Any: ...
    async def set_agent(self, name: Any, enabled: bool) -> Any: ...
    def set_lot(self, lot: float) -> None: ...
    def set_verdicts(self, verdicts: dict[tuple[str, str], str] | None) -> None: ...
    def stored(self) -> list[dict[str, Any]]: ...
    def views(self) -> dict[str, Any]: ...


@dataclass
class Case:
    """`signals`: las guardadas al arrancar; `auto`: si «Ejecutar solas» ya estaba marcada."""

    play: Play
    signals: list[dict[str, Any]] = field(default_factory=list)
    auto: bool = False


def backtest_result(verdict: str) -> dict[str, Any]:
    return {"verdict": verdict, "trades": 40, "total": -12.5, "halves": [0, 0], "p_profit": None, "p_random": None}


def comparable(signal: dict[str, Any]) -> dict[str, Any]:
    """Una señal guardada, sin los campos vacíos que el nuevo no escribe ni los que el original no tiene."""
    return {
        key: value
        for key, value in signal.items()
        if key not in IGNORED and not (key in OPTIONAL and (value is None or value is False))
    }


class Recorder:
    def __init__(self, desk: Desk) -> None:
        self.desk, self.broker, self.clock = desk, desk.broker, desk.clock
        self.steps: list[dict[str, Any]] = []
        self._orders = 0
        self._seen = {s["id"]: comparable(s) for s in desk.stored()}

    async def do(self, name: str, action: Awaitable[Any]) -> None:
        """Algo que pide el usuario: un error es una respuesta más."""
        try:
            self._add(name, {"result": await action})
        except Exception as error:
            self._add(name, {"error": str(error)})

    def _add(self, name: str, outcome: dict[str, Any]) -> None:
        step: dict[str, Any] = {"step": name, **{key: value for key, value in outcome.items() if value}}
        orders, self._orders = self.broker.orders[self._orders :], len(self.broker.orders)
        if orders:
            step["orders"] = orders
        now = {s["id"]: comparable(s) for s in self.desk.stored()}
        if changes := {key: diff for key, s in now.items() if (diff := self._changes(key, s))}:
            step["changes"] = changes
        self._seen = now
        if len(step) > 1:
            self.steps.append(step)

    def _changes(self, signal_id: str, signal: dict[str, Any]) -> dict[str, Any]:
        before = self._seen.get(signal_id, {})
        return {name: value for name, value in signal.items() if before.get(name, ...) != value}

    async def cycle(self, name: str = "ciclo", *, after: float = 2.0) -> None:
        """Una vuelta del bucle de fondo, `after` segundos después."""
        self.clock.now += after
        self._add(name, {"result": await self.desk.cycle()})

    async def at(self, bid: float, *, after: float = 2.0) -> None:
        """El precio cambia y pasa una vuelta."""
        self.broker.price(bid)
        await self.cycle(f"precio {bid}", after=after)

    async def cancelled(self, name: str, action: Coroutine[Any, Any, Any]) -> None:
        """La petición se cancela con la orden ya enviada, y después llega la respuesta."""
        self.broker.gate = asyncio.Event()
        task = asyncio.create_task(action)
        await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.wait([task])
        self.broker.gate.set()
        await asyncio.sleep(0.01)
        self.broker.gate = None
        self._add(name, {"cancelled": task.cancelled()})

    async def accept(self, signal_id: str) -> None:
        await self.do("aceptar", self.desk.accept(signal_id))


def signal(number: int = 1, side: Side = "long", **changes: Any) -> dict[str, Any]:
    """Señal pendiente: entrada a 2650, 1R de 5 y TP a 1R, 2R y 5R. Con otro número, otra vela anterior."""
    sign = 1 if side == "long" else -1
    timeframe, setup = changes.get("timeframe", "M15"), changes.get("setup", "pullback")
    tps = [2650.0 + sign * distance for distance in (5.0, 10.0, 25.0)]
    return {
        "id": f"{timeframe}-{START - number * 900}-{setup}-{side}",
        **{"symbol": "XAUUSD", "timeframe": timeframe, "setup": setup, "setup_name": "Pullback en tendencia"},
        **{"side": side, "bar_time": START - number * 900, "entry": 2650.0, "sl": 2650.0 - sign * 5.0, "tp": tps[-1]},
        **{"tps": tps, "tp1": tps[0], "stage": 0, "close_at": None, "confirm": "martillo", "zone": None},
        **{"initial": False, "agent": None, "agent_tried": [], "note": None, "probability": 0.55, "samples": 80},
        **{"status": "pending", "lot": 0.01, "outcome": None, "outcome_time": None, "exit_price": None, "pnl": None},
        **{"logged": False, "ticket": None, "open_time": None, "live_pnl": None, "created": NOW + number},
        **changes,
    }


def zone_signal(number: int, side: Side = "long", **changes: Any) -> dict[str, Any]:
    zone = {"tf": "H1", "kind": "ob", "start": START - 90000, "bottom": 2646.0, "top": 2651.0}
    return signal(number, side, setup="ob", setup_name="Order Block H1", zone=zone, confirm=None, **changes)


def flat_bars(closes: list[float], step: int, until: int) -> list[Bar]:
    """Velas planas con un spread de 0,20; la última es la que se forma en `until`."""
    first = until - until % step - step * (len(closes) - 1)
    return [Bar(first + i * step, price, price, price, price, 1, 20) for i, price in enumerate(closes)]


def mirrored(side: Side, price: float) -> float:
    """El mismo recorrido hacia abajo en una venta."""
    return price if side == "long" else round(5300.0 - price, 2)


# ---------- Escalera y trailing ----------


def ladder(side: Side) -> Play:
    """TP1, TP2, trailing y cierre en el SL."""

    async def play(r: Recorder) -> None:
        await r.accept(signal(1, side)["id"])
        for price in (2652.0, 2655.5, 2656.0, 2661.0):
            await r.at(mirrored(side, price))
        for minutes, closes in ((15, [2650.0, 2658.0, 2661.0]), (30, [2650.0, 2658.0, 2669.0, 2668.0])):
            until = START + minutes * 60 + 5
            r.broker.series["M15"] = flat_bars([mirrored(side, close) for close in closes], M15, until)
            await r.at(mirrored(side, closes[-1]))
            await r.cycle()
        r.broker.finish(101, "lost", r.broker.deals[101].position.sl)
        await r.cycle("cerrada en el SL")
        await r.cycle(after=90)

    return play


async def jump(r: Recorder) -> None:
    """El precio salta de la entrada a más allá de TP2, y luego del último TP."""
    await r.accept(signal()["id"])
    await r.at(2662.0)
    await r.at(2676.0)
    r.broker.finish(101, "won", 2675.2)
    await r.cycle("cerrada en el TP")


async def trailing_closes(r: Recorder) -> None:
    """Al cerrar la vela, el precio ya está por debajo del SL del trailing."""
    await r.accept(signal()["id"])
    await r.at(2655.5)
    r.broker.series["M15"] = flat_bars([2650.0, 2671.0, 2654.0], M15, START + 1805)
    await r.at(2654.0)
    await r.cycle()


async def moved_by_hand(r: Recorder) -> None:
    """Un SL más ajustado no se afloja y el TP puesto a mano se respeta."""
    await r.accept(signal()["id"])
    await r.broker.modify_position(101, 2654.0, 2690.0)
    await r.cycle("niveles cambiados desde el celular")
    await r.at(2655.5)
    await r.at(2661.0)


async def rejected_partial(r: Recorder) -> None:
    """Se reintenta a los 5 segundos."""
    await r.accept(signal()["id"])
    r.broker.replies = [Reply(OrderRejectedError(REJECTED))]
    await r.at(2655.5)
    await r.at(2655.6)
    await r.at(2655.7, after=4)


async def partial_answer_lost(r: Recorder) -> None:
    """El parcial entra y su respuesta se pierde."""
    await r.accept(signal()["id"])
    r.broker.replies = [LOST_ANSWER]
    await r.at(2655.5)
    await r.at(2655.6, after=6)


async def stop_rejected_after_partial(r: Recorder) -> None:
    """El parcial entra y el SL se rechaza."""
    await r.accept(signal()["id"])
    r.broker.replies = [Reply(), Reply(OrderRejectedError(REJECTED))]
    await r.at(2655.5)
    await r.at(2655.6, after=6)


def sized(lot: float) -> Play:
    async def play(r: Recorder) -> None:
        r.desk.set_lot(lot)
        await r.accept(signal()["id"])
        await r.at(2655.5)
        await r.at(2661.0)

    return play


# ---------- Decisiones del usuario ----------


async def close_one(r: Recorder) -> None:
    first, second = signal(1)["id"], signal(2, "short")["id"]
    await r.accept(first)
    await r.accept(first)
    await r.do("rechazar una ejecutada", r.desk.decide(first, "reject"))
    await r.do("quitar una abierta", r.desk.decide(first, "dismiss"))
    await r.at(2652.0)
    await r.do("cerrar", r.desk.close(first))
    await r.do("cerrar otra vez", r.desk.close(first))
    await r.accept(second)
    r.broker.history_ready = False
    await r.do("cerrar sin historial", r.desk.close(second))
    await r.cycle()
    r.broker.history_ready = True
    await r.cycle("ya está en el historial")
    await r.accept("M15-0-rsi-long")


async def open_answer_lost(r: Recorder) -> None:
    """La orden entra, su respuesta se pierde y el usuario vuelve a pulsar «Aceptar»."""
    r.broker.replies = [LOST_ANSWER]
    await r.accept(signal()["id"])
    await r.accept(signal()["id"])
    await r.cycle()


async def open_cancelled(r: Recorder) -> None:
    """La página se cierra mientras MetaTrader abre la orden."""
    await r.cancelled("aceptar y cerrar la página", r.desk.accept(signal()["id"]))
    await r.accept(signal()["id"])


async def decisions(r: Recorder) -> None:
    ids = [signal(number)["id"] for number in range(1, 4)]
    await r.do("rechazar", r.desk.decide(ids[0], "reject"))
    await r.do("rechazar otra vez", r.desk.decide(ids[0], "reject"))
    await r.do("declinar una pendiente", r.desk.decide(ids[1], "decline"))
    await r.do("declinar una perdida", r.desk.decide(ids[2], "decline"))
    r.broker.replies = [Reply(OrderRejectedError("MetaTrader no aceptaría la orden: No money (código 10019)."))]
    await r.accept(ids[1])
    await r.accept(ids[1])
    await r.cycle(after=90)


async def swept(r: Recorder) -> None:
    await r.cycle(after=62)
    await r.cycle()


# ---------- Cerrar todo en un TP ----------


async def close_at_one(r: Recorder) -> None:
    first, second, third = signal(1)["id"], signal(2, "short")["id"], signal(3)["id"]
    for signal_id in (first, second, third):
        await r.accept(signal_id)
    await r.do("TP1", r.desk.close_at(first, 1))
    await r.do("TP4", r.desk.close_at(first, 4))
    await r.at(2655.5)
    r.broker.finish(101, "won", 2655.2)
    await r.cycle("cerrada en TP1")
    await r.do("ya cerrada", r.desk.close_at(first, 2))
    await r.do("TP2", r.desk.close_at(second, 2))
    await r.do("el último", r.desk.close_at(second, None))
    await r.do("TP1 ya pasado", r.desk.close_at(third, 1))
    await r.cycle()


async def close_at_button(r: Recorder) -> None:
    ids = [signal(number)["id"] for number in range(1, 5)]
    await r.accept(ids[0])
    await r.accept(ids[1])
    await r.do("TP2 en su tarjeta", r.desk.close_at(ids[1], 2))
    await r.do("botón TP1", r.desk.close_at_all(1))
    await r.do("abrir con el botón", r.desk.accept(ids[2]))
    r.broker.replies = [Reply(), Reply(OrderRejectedError(REJECTED))]
    await r.do("abrir y no poder cambiar el TP", r.desk.accept(ids[3]))
    await r.cycle()
    r.broker.replies = [Reply(OrderRejectedError(REJECTED))]
    await r.do("botón TP3", r.desk.close_at_all(3))
    await r.cycle()
    await r.do("apagar el botón", r.desk.close_at_all(None))
    await r.do("botón TP5", r.desk.close_at_all(5))
    await r.cycle()


# ---------- Cierres en grupo y posiciones de fuera ----------


def group(which: str) -> Play:
    async def play(r: Recorder) -> None:
        await r.accept(signal(1)["id"])
        await r.accept(signal(2, "short")["id"])
        r.broker.add_external(900, profit=3.0, time=START - 50)
        r.broker.add_external(901, "short", profit=0.0, time=START - 60)
        await r.at(2656.0)
        r.broker.replies = [Reply(OrderRejectedError("Market closed"))]
        await r.do(f"cerrar {which}", r.desk.close_group(which))
        await r.cycle()

    return play


async def external(r: Recorder) -> None:
    r.broker.add_external(900, time=START - 50)
    r.broker.add_external(901, "short", time=START - 40)
    await r.cycle()
    await r.do("cerrar", r.desk.close_external(900))
    await r.do("ya no está", r.desk.close_external(900))
    await r.at(2648.0)


# ---------- Agentes ----------

VERDICTS = {
    ("pullback", "M15"): "rentable",
    ("rsi", "M15"): "rentable",
    ("ob", "M15"): "sin confirmar",
    ("ob", "M30"): "no rentable",
}


async def agents_without_backtest(r: Recorder) -> None:
    """Un agente no repite la señal que ya intentó, pero otro puede intentarla."""
    await r.do("zonas", r.desk.set_agent("zones", True))
    await r.cycle()
    r.desk.set_verdicts(VERDICTS)
    await r.cycle()
    await r.do("ejecutar solas", r.desk.set_agent("auto", True))
    await r.cycle()


async def agents_open(r: Recorder) -> None:
    """Una a la vez por estrategia y temporalidad, según el veredicto y sin las de antes de activarlo."""
    r.desk.set_verdicts(VERDICTS)
    await r.do("zonas", r.desk.set_agent("zones", True))
    await r.cycle()
    r.broker.replies = [Reply(OrderRejectedError("Tu cuenta es de tipo netting y ya tiene una posición abierta."))]
    await r.cycle("ejecutar solas desde el arranque")
    await r.do("apagar patrones", r.desk.set_agent("patterns", False))
    await r.do("apagar zonas", r.desk.set_agent("zones", False))
    await r.cycle()


# ---------- Velas ----------


async def live_market(r: Recorder) -> None:
    """Dos días de velas sintéticas, de 5 en 5 minutos: señales, zonas, agentes y su seguimiento."""
    history = candles.history(MARKETS[0])
    series = {tf: (step, candles.resample(history, step)) for tf, step in STEPS.items()}
    profitable = ("ob", "fvg", "rsi", "pullback")
    r.desk.set_verdicts({(setup, tf): "rentable" for setup in profitable for tf in ("M15", "M30", "H1")})
    for agent in ("zones", "auto"):
        await r.do(agent, r.desk.set_agent(agent, True))
    for number in range(FIRST, FIRST + COUNT):
        time, price = history[number]["time"], history[number]["close"]
        for tf, (step, whole) in series.items():
            forming = candles.resample(history[number - 48 : number + 1], step)[-1]
            closed = [candle for candle in whole if candle["time"] < forming["time"]][-260:]
            r.broker.series[tf] = [Bar(**candle) for candle in (*closed, forming)]
        r.broker.series["M5"] = [Bar(**candle) for candle in history[number - 3000 : number + 1]]
        r.broker.now = Quote(price, round(price + 0.2, 2), time)
        r.broker.touch_levels()
        await r.cycle(f"vela {number - FIRST}", after=15)
        if number % 60 == 0:
            r.steps.append({"step": "gráfica", "result": r.desk.views()})


STEPS = {"M15": M15, "M30": M30, "H1": H1, "H4": H4}
FIRST, COUNT = 10240, 480  # un tramo con señales de todas las estrategias

CASES = {
    **{f"escalera {side}": Case(ladder(side), [signal(1, side)]) for side in SIDES},
    "salto de dos TP": Case(jump, [signal()]),
    "el trailing cierra": Case(trailing_closes, [signal()]),
    "niveles a mano": Case(moved_by_hand, [signal()]),
    "parcial rechazado": Case(rejected_partial, [signal()]),
    **{f"lotaje {lot}": Case(sized(lot), [signal()]) for lot in (0.01, 0.02, 0.05)},
    "cerrar": Case(close_one, [signal(1), signal(2, "short")]),
    "decisiones": Case(decisions, [signal(1), signal(2), signal(3, status="missed")]),
    "se quitan solas": Case(swept, [signal(1), signal(2, status="missed"), signal(30, created=None)]),
    "cerrar en un TP": Case(close_at_one, [signal(1), signal(2, "short"), signal(3)]),
    "botones TP": Case(close_at_button, [signal(number) for number in range(1, 5)]),
    **{f"grupo {which}": Case(group(which), [signal(1), signal(2, "short")]) for which in ("all", "profit", "loss")},
    "posiciones de fuera": Case(external),
    "agentes sin backtest": Case(agents_without_backtest, [zone_signal(1), signal(3), signal(4, initial=True)]),
    "agentes": Case(
        agents_open,
        [
            *(zone_signal(1), zone_signal(2), zone_signal(3, timeframe="M30"), zone_signal(4, "short", created=1.0)),
            *(signal(5), signal(6, setup="rsi"), signal(7, setup="scalp"), signal(8, setup="breakout")),
        ],
        auto=True,
    ),
    "oro en vivo": Case(live_market),
}
# Fallos corregidos: aquí la referencia demuestra el del original.
FIXED = {
    "sl rechazado tras el parcial": Case(stop_rejected_after_partial, [signal()]),
    "respuesta perdida en el parcial": Case(partial_answer_lost, [signal()]),
    "respuesta perdida al abrir": Case(open_answer_lost, [signal()]),
    "petición cancelada al abrir": Case(open_cancelled, [signal()]),
}
