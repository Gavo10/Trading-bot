"""Soportes, resistencias y Fibonacci. Solo se dibujan y se estudian: no abren operaciones ni filtran señales.

- Soportes y resistencias: los swings de las últimas SR_BARS velas que están a menos de SR_TOLERANCE × ATR se agrupan;
  cada grupo con al menos SR_MIN_TOUCHES es un nivel. Máximos y mínimos cuentan juntos: un soporte roto que luego frena
  al precio desde abajo es el mismo nivel, ahora resistencia.
- Impulso: un zigzag une los extremos en los que el precio giró al menos ZIGZAG_ATR × ATR; el impulso es el mayor de sus
  3 últimos tramos, contando el que se forma. Así sigue siendo el mismo mientras el precio lo corrige sin romper su
  inicio.
- Fibonacci, del inicio A al final B del impulso: los retrocesos son B - r × (B - A), donde podría acabar la corrección,
  y las extensiones A + r × (B - A), hasta dónde podría llegar si supera B.
- Estudio (`study`): qué habría pasado entrando con una orden limitada en cada retroceso, con el SL en A y tres salidas
  por separado (TARGETS). CONTROL_LEVELS son niveles que no son de Fibonacci, para ver si los suyos son especiales.
"""

from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import NamedTuple

from app.domain import indicators, patterns
from app.domain.models import Bar, PriceSeries
from app.domain.results import (
    ChartLevels,
    Fibonacci,
    FibonacciLevel,
    LevelParameters,
    Study,
    StudyRow,
    StudyTarget,
    SupportResistance,
)

PIVOT = 5  # swing de los soportes y resistencias: velas a cada lado que no lo superan
SR_BARS = 500
SR_TOLERANCE = 0.5
SR_MIN_TOUCHES = 2
SR_PER_SIDE = 3

ZIGZAG_ATR = 3.0
RETRACEMENTS = (0.236, 0.382, 0.5, 0.618, 0.786)
EXTENSIONS = (1.272, 1.618)

STUDY_LEVELS = (0.382, 0.5, 0.618, 0.786)  # 23.6 % no: casi cualquier corrección lo toca
CONTROL_LEVELS = (0.45, 0.70)
TARGETS = (0.0, 1.272, 1.618)  # 0 es B: el precio vuelve al final del impulso
STUDY_MAX_BARS = {"M15": 960, "M30": 480, "H1": 240}  # 10 días, como el backtest

_STUDY_DEFAULT_BARS = 1000
_STUDY_MIN_BARS = 200
_STOPPED = -1.0  # R de una operación que salta el SL


class Pivot(NamedTuple):
    """Extremo del precio. `kind`: +1 máximo, -1 mínimo."""

    bar: int
    price: float
    kind: int


# ---------- Zigzag e impulso ----------


class ZigZag:
    """Extremos en los que el precio giró al menos `deviation` × ATR, vela a vela. `points`: los ya confirmados;
    `extreme`: el del tramo que se forma."""

    def __init__(self, deviation: float = ZIGZAG_ATR) -> None:
        self.points: list[Pivot] = []
        self.extreme: Pivot | None = None
        self._deviation = deviation
        self._range: tuple[Pivot, Pivot] | None = None  # (máximo, mínimo) antes del primer giro

    def update(self, i: int, high: float, low: float, atr: float | None) -> None:
        if atr is None:
            return
        turn = self._deviation * atr
        if self.extreme is None:
            self._start(Pivot(i, high, 1), Pivot(i, low, -1), turn)
        elif self.extreme.kind == 1:
            if high > self.extreme.price:
                self.extreme = Pivot(i, high, 1)
            if self.extreme.price - low >= turn:
                self._confirm(self.extreme, Pivot(i, low, -1))
        else:
            if low < self.extreme.price:
                self.extreme = Pivot(i, low, -1)
            if high - self.extreme.price >= turn:
                self._confirm(self.extreme, Pivot(i, high, 1))

    def _start(self, high: Pivot, low: Pivot, turn: float) -> None:
        """Busca el primer giro: el extremo más antiguo es el primer punto."""
        if self._range is None:
            self._range = (high, low)
            return
        highest, lowest = self._range
        if high.price > highest.price:
            highest = high
        if low.price < lowest.price:
            lowest = low
        self._range = (highest, lowest)
        if highest.price - lowest.price >= turn:
            self._confirm(*((highest, lowest) if highest.bar < lowest.bar else (lowest, highest)))

    def _confirm(self, point: Pivot, extreme: Pivot) -> None:
        self.points.append(point)
        self.extreme = extreme

    def impulse(self) -> tuple[Pivot, Pivot] | None:
        """(A, B) del mayor de los 3 últimos tramos; a igualdad, el más reciente."""
        if self.extreme is None:
            return None
        legs = list(pairwise([*self.points[-3:], self.extreme]))
        return max(reversed(legs), key=lambda leg: abs(leg[1].price - leg[0].price), default=None)


def retracement(a: float, b: float, r: float) -> float:
    return b - r * (b - a)


def extension(a: float, b: float, r: float) -> float:
    return a + r * (b - a)


def zigzag(bars: Sequence[Bar], atr: Sequence[float | None]) -> ZigZag:
    zz = ZigZag()
    for i, bar in enumerate(bars):
        zz.update(i, bar.high, bar.low, atr[i])
    return zz


def fibonacci(bars: Sequence[Bar], atr: Sequence[float | None], digits: int) -> Fibonacci | None:
    """Fibonacci del último impulso de las velas cerradas `bars`, o None si aún no hay ninguno."""
    zz = zigzag(bars, atr)
    leg = zz.impulse()
    if leg is None:
        return None
    start, end = leg
    a, b = start.price, end.price
    if a == b:
        return None
    levels: list[FibonacciLevel] = [
        {"kind": "edge", "ratio": 1.0, "price": a},
        *(
            FibonacciLevel(kind="retracement", ratio=r, price=retracement(a, b, r))
            for r in sorted(RETRACEMENTS, reverse=True)
        ),
        {"kind": "edge", "ratio": 0.0, "price": b},
        *(FibonacciLevel(kind="extension", ratio=r, price=extension(a, b, r)) for r in EXTENSIONS),
    ]
    for level in levels:
        level["price"] = round(level["price"], digits)
    last_atr = atr[-1]
    return {
        "dir": 1 if b > a else -1,
        "a": {"time": bars[start.bar].time, "price": round(a, digits)},
        "b": {"time": bars[end.bar].time, "price": round(b, digits)},
        "b_confirmed": (end.bar, b) in {(p.bar, p.price) for p in zz.points[-2:]},
        "atr": round(last_atr, digits + 1) if last_atr is not None else None,
        "levels": levels,
        "now": round((b - bars[-1].close) / (b - a), 4),
    }


# ---------- Soportes y resistencias ----------


def swings(bars: Sequence[Bar], n: int = PIVOT) -> list[Pivot]:
    """Máximos y mínimos con `n` velas a cada lado que no los superan. Los de las últimas `n` velas aún no se saben."""
    out = []
    for i in range(n, len(bars) - n):
        high, low = bars[i].high, bars[i].low
        left, right = bars[i - n : i], bars[i + 1 : i + n + 1]
        if high > max(b.high for b in left) and high >= max(b.high for b in right):
            out.append(Pivot(i, high, 1))
        if low < min(b.low for b in left) and low <= min(b.low for b in right):
            out.append(Pivot(i, low, -1))
    return out


def _grouped(points: Sequence[Pivot], tolerance: float) -> list[list[Pivot]]:
    """Agrupa los puntos que están a menos de `tolerance` del más bajo de su grupo."""
    groups: list[list[Pivot]] = []
    for point in sorted(points, key=lambda p: p.price):
        if groups and point.price - groups[-1][0].price <= tolerance:
            groups[-1].append(point)
        else:
            groups.append([point])
    return groups


def support_resistance(bars: Sequence[Bar], atr: Sequence[float | None], digits: int) -> list[SupportResistance]:
    """Los SR_PER_SIDE niveles más cercanos por encima y por debajo del último cierre, de arriba abajo."""
    last_atr = atr[-1] if bars else None
    if last_atr is None:
        return []
    recent, close = bars[-SR_BARS:], bars[-1].close
    levels = [
        (sum(p.price for p in group) / len(group), group)
        for group in _grouped(swings(recent), SR_TOLERANCE * last_atr)
        if len(group) >= SR_MIN_TOUCHES
    ]
    above = [level for level in levels if level[0] > close][:SR_PER_SIDE]
    below = [level for level in levels if level[0] < close][-SR_PER_SIDE:]
    return [
        {
            "role": "resistance" if price > close else "support",
            "price": round(price, digits),
            "touches": len(group),
            "last": recent[max(p.bar for p in group)].time,
        }
        for price, group in reversed(below + above)
    ]


def chart(bars: Sequence[Bar], atr: Sequence[float | None], digits: int) -> ChartLevels:
    """Lo que dibuja la gráfica en una temporalidad."""
    return {"sr": support_resistance(bars, atr, digits), "fib": fibonacci(bars, atr, digits)}


def describe() -> LevelParameters:
    """Parámetros, para explicarlos en la página."""
    return {
        "pivot": PIVOT,
        "sr_bars": SR_BARS,
        "sr_tolerance": SR_TOLERANCE,
        "sr_min_touches": SR_MIN_TOUCHES,
        "sr_per_side": SR_PER_SIDE,
        "zigzag_atr": ZIGZAG_ATR,
        "retracements": list(RETRACEMENTS),
        "extensions": list(EXTENSIONS),
        "study_levels": list(STUDY_LEVELS),
        "control_levels": list(CONTROL_LEVELS),
        "targets": list(TARGETS),
        "max_bars": STUDY_MAX_BARS,
    }


# ---------- Estudio del historial ----------


class _LimitOrder(NamedTuple):
    """Orden limitada en un retroceso. `sign`: +1 compra, -1 venta; `origin`: A, donde va el SL."""

    sign: int
    level: float
    origin: float
    targets: list[float]


def target_price(a: float, b: float, target: float) -> float:
    return b if target == 0 else extension(a, b, target)


def break_even(r: float, target: float) -> float:
    """Parte de aciertos que necesita entrar en el retroceso `r` para no perder, sin costes."""
    risk = 1 - r
    reward = r if target == 0 else r + target - 1
    return risk / (risk + reward)


def _walk(prices: PriceSeries, start: int, order: _LimitOrder, entry: float, max_bars: int) -> list[float] | None:
    """R de cada TP, cada uno por separado, de un trade abierto antes de la vela `start`. None si aún faltan velas para
    saberlo. Como en `exits.simulate`, si una vela toca el SL y un TP cuenta el SL."""
    high, low, close, spread = prices.high, prices.low, prices.close, prices.spread
    sign, _, sl, targets = order
    risk, long = abs(entry - sl), sign > 0
    out: list[float | None] = [None] * len(targets)
    end = min(start + max_bars, len(close))
    for j in range(start, end):
        cost = 0.0 if long else spread[j]
        top, bottom = high[j] + cost, low[j] + cost
        if bottom <= sl if long else top >= sl:
            return [_STOPPED if x is None else x for x in out]
        for k, tp in enumerate(targets):
            if out[k] is None and (top >= tp if long else bottom <= tp):
                out[k] = sign * (tp - entry) / risk
        if None not in out:
            return [x for x in out if x is not None]
    if start + max_bars > len(close):
        return None
    last = close[end - 1] + (0.0 if long else spread[end - 1])
    return [sign * (last - entry) / risk if x is None else x for x in out]


def _is_filled(prices: PriceSeries, i: int, order: _LimitOrder) -> bool:
    """La vela `i` llega a la orden: una compra entra al Ask y una venta al Bid."""
    if order.sign > 0:
        return prices.low[i] + prices.spread[i] <= order.level
    return prices.high[i] >= order.level


def _limit_trade(prices: PriceSeries, i: int, opening: float, order: _LimitOrder, max_bars: int) -> list[float] | None:
    """R de cada TP de una orden que entra en la vela `i`. None si no hay operación o aún no se sabe cómo acaba."""
    long, spread = order.sign > 0, prices.spread[i]
    # si la vela abrió más allá de la orden, se entra a la apertura
    entry = min(order.level, opening + spread) if long else max(order.level, opening)
    if (entry - order.origin) * order.sign <= 0:
        return None  # abrió más allá de A
    if prices.low[i] <= order.origin if long else prices.high[i] + spread >= order.origin:
        return [_STOPPED] * len(order.targets)
    return _walk(prices, i + 1, order, entry, max_bars)


def _study_trades(
    bars: Sequence[Bar], prices: PriceSeries, ratios: Sequence[float], max_bars: int
) -> tuple[dict[float, list[list[float]]], int]:
    """({retroceso: R de cada TP de sus operaciones}, impulsos con alguna entrada). Cada impulso da como mucho una
    entrada por nivel."""
    atr = indicators.atr(bars, patterns.ATR_PERIOD)
    results: dict[float, list[list[float]]] = {r: [] for r in ratios}
    taken: set[tuple[int, int, float]] = set()
    zz = ZigZag()
    for i, bar in enumerate(bars):
        leg = zz.impulse()  # el de la vela anterior: la orden limitada ya estaba puesta
        zz.update(i, bar.high, bar.low, atr[i])
        if leg is None or atr[i] is None or leg[0].price == leg[1].price:
            continue
        start, a, b = leg[0].bar, leg[0].price, leg[1].price
        sign, targets = 1 if b > a else -1, [target_price(a, b, t) for t in TARGETS]
        for r in ratios:
            if (start, sign, r) in taken:
                continue
            order = _LimitOrder(sign, retracement(a, b, r), a, targets)
            if _is_filled(prices, i, order):
                taken.add((start, sign, r))
                trade = _limit_trade(prices, i, bar.open, order, max_bars)
                if trade is not None:
                    results[r].append(trade)
    return results, len({(start, sign) for start, sign, _ in taken})


def _study_target(ratio: float, target: float, values: Sequence[float]) -> StudyTarget:
    return {
        "ratio": target,
        "hit": round(sum(1 for v in values if v > 0) / len(values), 4) if values else None,
        "avg_r": round(sum(values) / len(values), 4) if values else None,
        "break_even": round(break_even(ratio, target), 4),
    }


def study(bars: Sequence[Bar], tf: str, point: float) -> Study:
    """Qué habría pasado en las velas cerradas `bars` entrando en cada retroceso del impulso de cada momento."""
    ratios = sorted(STUDY_LEVELS + CONTROL_LEVELS)
    max_bars = STUDY_MAX_BARS.get(tf, _STUDY_DEFAULT_BARS)
    results, impulses = _study_trades(bars, PriceSeries.from_bars(bars, point), ratios, max_bars)
    rows: list[StudyRow] = [
        {
            "ratio": r,
            "fib": r in STUDY_LEVELS,
            "trades": len(results[r]),
            "targets": [_study_target(r, t, [trade[k] for trade in results[r]]) for k, t in enumerate(TARGETS)],
        }
        for r in ratios
    ]
    return {
        "tf": tf,
        "bars": len(bars),
        "from": bars[0].time if bars else None,
        "to": bars[-1].time if bars else None,
        "impulses": impulses,
        "rows": rows,
    }


def study_all(bars_by_tf: Mapping[str, Sequence[Bar]], point: float) -> dict[str, Study]:
    """El estudio de cada temporalidad con velas suficientes."""
    return {tf: study(bars, tf, point) for tf, bars in bars_by_tf.items() if len(bars) > _STUDY_MIN_BARS}
