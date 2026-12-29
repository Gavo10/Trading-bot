"""Salida escalonada con trailing stop de todas las señales del bot.

- SL a SL_ATR × ATR de la temporalidad de la señal: el riesgo, 1R.
- TP1, TP2 y TP3 a TP_ATR × ATR: 1R, 2R y 5R. TP3 es el TP de la posición en MetaTrader, un tope de seguridad lejano: lo
  normal es que la salida la dé el trailing, para no cortar los mejores trades.
- En TP1 y TP2 se cierra una parte si el lotaje lo permite (`parts`).
- Al tocar TP1 el SL pasa a la entrada (break even) y al tocar TP2, a TP1.
- Desde TP1, al cierre de cada vela de la temporalidad de la señal, el SL sigue al mejor cierre desde la entrada a
  TRAIL_ATR × ATR. Nunca retrocede: vale el más ajustado de los dos.

ICT del oro y las estrategias de YouTube van aparte (`whole_until_last`): sin parciales ni trailing, como en los videos
de los que salen. El primer TP de ICT solo pone el SL en break even y el segundo lo cierra todo; las de YouTube tienen
un solo TP.

Las señales de Telegram usan el mismo SL escalonado (`reached` y `stop_after`) con sus propios niveles y sin trailing.
"""

import math
from collections.abc import Sequence
from typing import Literal, NamedTuple

from app.domain import ict, youtube
from app.domain.models import PriceSeries, Side, direction
from app.domain.results import ExitParameters

SL_ATR = 2.0
TP_ATR = (2.0, 4.0, 10.0)
TP_COUNT = len(TP_ATR)
TRAIL_ATR = 3.0
TRAIL_FROM = 1  # TP tocados para que empiece el trailing
_TRAIL_MIN_STEP = 0.1  # en ATR: el trailing solo mueve el SL si lo ajusta al menos esto, para enviar menos órdenes

_NOTHING_LEFT = 1e-9


class Ladder(NamedTuple):
    """Niveles de una operación."""

    side: Side
    entry: float
    sl: float
    tps: Sequence[float]


class TradeResult(NamedTuple):
    """Resultado en precio por unidad de lotaje, TP tocados, índice de la última vela y motivo de la salida."""

    profit: float
    stage: int
    last_bar: int
    reason: Literal["sl", "tp", "horizon"]


def plan(side: Side, entry: float, atr: float) -> Ladder:
    """SL y TP de una entrada a `entry` con el ATR de su temporalidad."""
    sign = direction(side)
    return Ladder(side, entry, entry - sign * SL_ATR * atr, tuple(entry + sign * k * atr for k in TP_ATR))


def trail_distance(entry: float, tp1: float) -> float:
    """Distancia del trailing, en precio. Se mide con TP1 y no con el SL, que se va moviendo."""
    return TRAIL_ATR * (abs(tp1 - entry) / TP_ATR[0])


def trail_stop(side: Side, best: float, distance: float) -> float:
    """SL del trailing: a `distance` del mejor cierre desde la entrada (en una venta, el más bajo, al Ask)."""
    return best - distance if side == "long" else best + distance


def next_trail_stop(side: Side, entry: float, tp1: float, best: float, current: float, digits: int) -> float | None:
    """SL al que debe pasar el trailing, o None si el actual ya vale."""
    stop = round(trail_stop(side, best, trail_distance(entry, tp1)), digits)
    atr = abs(tp1 - entry) / TP_ATR[0]
    if tighter(side, stop, current) == current or abs(stop - current) < _TRAIL_MIN_STEP * atr:
        return None
    return stop


def tighter(side: Side, a: float, b: float) -> float:
    """El SL más ajustado de los dos."""
    return max(a, b) if side == "long" else min(a, b)


def level_problem(side: Side, price: float, sl: float | None, tp: float | None) -> str | None:
    """Por qué no vale un SL o un TP nuevo con el precio de cierre actual (Bid en una compra, Ask en una venta), o
    None si valen. El SL tiene que quedar del lado de las pérdidas y el TP del de las ganancias."""
    is_long = side == "long"
    trade, below, above = (
        ("una compra", "por debajo", "por encima") if is_long else ("una venta", "por encima", "por debajo")
    )
    if sl is not None and (sl <= 0 or (sl >= price if is_long else sl <= price)):
        return f"El SL de {trade} tiene que quedar {below} del precio actual ({price:g})."
    if tp is not None and (tp <= 0 or (tp <= price if is_long else tp >= price)):
        return f"El TP de {trade} tiene que quedar {above} del precio actual ({price:g})."
    return None


def stop_after(entry: float, sl: float, tps: Sequence[float], stage: int) -> float:
    """SL que corresponde tras tocar `stage` TP: el inicial, la entrada (TP1) o el TP anterior (TP2 en adelante)."""
    if stage <= 0:
        return sl
    if stage == 1:
        return entry
    return tps[min(stage, len(tps)) - 2]


def reached(side: Side, tps: Sequence[float], stage: int, bid: float, ask: float) -> int:
    """TP tocados con el precio actual, partiendo de `stage`: nunca retrocede. Una compra se cierra al Bid y una venta
    al Ask, así que se mide con ese precio."""
    price = bid if side == "long" else ask
    while stage < len(tps) and (price >= tps[stage] if side == "long" else price <= tps[stage]):
        stage += 1
    return stage


def parts(volume: float, volume_min: float, volume_step: float, count: int = TP_COUNT) -> list[float]:
    """Lotes que se cierran en cada TP; el del último es el resto.

    Partes iguales si se puede, con lo que sobre en TP1. Si el lotaje no da para tantas, una en TP1 y el resto en el
    último. Con el lotaje mínimo, nada hasta el último."""
    units = round(volume / volume_step)
    min_units = max(1, math.ceil(volume_min / volume_step - 1e-9))
    pieces = min(count, units // min_units)
    if pieces <= 1:
        return [0.0] * (count - 1) + [volume]
    sizes = [units // pieces] * pieces
    sizes[0] += units - sum(sizes)
    out = [0.0] * count
    for k, size in enumerate(sizes[:-1]):
        out[k] = round(size * volume_step, 8)
    out[-1] = round(volume - sum(out), 8)
    return out


def partial(size: float, held: float, volume_min: float, volume_step: float) -> float:
    """Lotes que se pueden cerrar de una parte de `size` dejando abierto al menos el mínimo. 0 si no cabe."""
    lots = int(min(size, held - volume_min) / volume_step + 1e-9) * volume_step
    return round(lots, 8) if lots >= volume_min - 1e-9 else 0.0


def whole_until_last(setup: str) -> bool:
    """La estrategia cierra toda la posición en el último TP, sin parciales ni trailing."""
    return setup == ict.SETUP or setup in youtube.SETUPS


def shares_of(setup: str, volume: float, volume_min: float, volume_step: float, count: int) -> list[float]:
    """Parte del lotaje que se cierra en cada uno de los `count` TP de una señal de `setup`."""
    if whole_until_last(setup) or volume <= 0:
        return [0.0] * (count - 1) + [1.0]
    return [p / volume for p in parts(volume, volume_min, volume_step, count)]


def fractions(volume: float, volume_min: float, volume_step: float) -> list[float]:
    """`parts` como fracción del lotaje."""
    return [p / volume for p in parts(volume, volume_min, volume_step)] if volume > 0 else [0.0, 0.0, 1.0]


def simulate(
    prices: PriceSeries, start: int, trade: Ladder, shares: Sequence[float], max_bars: int, trail: float | None = None
) -> TradeResult | None:
    """Trade abierto al empezar la vela `start`. None si aún faltan velas para saber cómo acaba.

    En cada vela va primero el SL vigente al empezarla (si toca SL y TP no se sabe qué fue antes: cuenta el SL) y luego
    los TP. El SL que mueven un TP o el trailing (`trail`, en precio) vale desde la vela siguiente. Una compra se cierra
    al Bid, el precio de las velas, y una venta al Ask. Lo que siga abierto tras `max_bars` velas se valora al cierre de
    la última."""
    side, entry, sl, tps = trade
    high, low, close, spread = prices.high, prices.low, prices.close, prices.spread
    long, sign = side == "long", direction(side)
    left, profit, stage, stop, best = 1.0, 0.0, 0, sl, entry
    end = start + max_bars
    for j in range(start, min(end, len(close))):
        cost = 0.0 if long else spread[j]
        top, bottom = high[j] + cost, low[j] + cost
        if bottom <= stop if long else top >= stop:
            return TradeResult(profit + left * sign * (stop - entry), stage, j, "sl")
        new_stop = stop
        while stage < len(tps) and (top >= tps[stage] if long else bottom <= tps[stage]):
            part = left if stage == len(tps) - 1 else min(shares[stage], left)
            profit += part * sign * (tps[stage] - entry)
            left -= part
            stage += 1
            new_stop = tighter(side, new_stop, stop_after(entry, sl, tps, stage))
        if left <= _NOTHING_LEFT:
            return TradeResult(profit, stage, j, "tp")
        price = close[j] + cost
        best = max(best, price) if long else min(best, price)
        if trail is not None and stage >= TRAIL_FROM:
            new_stop = tighter(side, new_stop, trail_stop(side, best, trail))
        stop = new_stop
    if end > len(close):
        return None
    exit_price = close[end - 1] + (0.0 if long else spread[end - 1])
    return TradeResult(profit + left * sign * (exit_price - entry), stage, end - 1, "horizon")


def describe() -> ExitParameters:
    """Parámetros de la salida, para explicarla en la página."""
    return {
        "sl_atr": SL_ATR,
        "tp_atr": list(TP_ATR),
        "tp_count": TP_COUNT,
        "trail_atr": TRAIL_ATR,
        "trail_from": TRAIL_FROM,
    }
