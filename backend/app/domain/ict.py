"""ICT en el oro, con los pasos del video «La Mejor Estrategia De Trading Con ICT En El Oro» (Alex Ruiz), entrando en el
order block (la «forma 2» del video).

1. Solo oro y una operación al día, entre las 20 y las 22, hora de Nueva York.
2. Antes de las 20, el último máximo y el último mínimo de M15: velas con SWING velas más bajas (o más altas) a cada
   lado.
3. Cuando una vela de M1 rompe uno de los dos, se espera el cambio de estructura en contra: un cierre más allá del
   último máximo (o mínimo) de M1 anterior al extremo de la ruptura. Su order block es la última vela contraria antes de
   ese extremo.
4. Entrada cuando el precio vuelve a la apertura del order block, antes de las 22, a mercado al cierre de esa vela: el
   bot no deja órdenes pendientes. Si antes pierde el extremo de la ruptura, no hay operación ese día.
5. SL en el extremo de la ruptura, TP a TARGET_R veces el riesgo y break even al llegar a 1R, sin parciales ni trailing:
   por eso sus TP son dos, 1R (solo mueve el SL) y 2R.

Romper el máximo da una venta y romper el mínimo, una compra: ICT lo lee como una manipulación para tomar liquidez.
"""

from collections.abc import Sequence

import numpy as np

from app.domain.broker_time import us_dst, utc_offsets
from app.domain.models import DAY_SECONDS, Bar, Setup, SetupKind, Side, direction

SETUP: SetupKind = "ict"
NAME = "ICT del oro"
TIMEFRAME = "M1"
SESSION_HOURS = (20, 22)  # hora de Nueva York
REFERENCE_SECONDS = 900  # M15
SWING = 2
TARGET_R = 2.0
BREAK_EVEN_R = 1.0
SHARES = (0.0, 1.0)  # en el backtest: nada en el TP de break even, todo en el último
_SWING_LOOKBACK = 300  # velas de M1 en las que se busca el máximo o mínimo anterior a la ruptura
_REFERENCE_LOOKBACK = 400  # velas de M15 en las que se busca el máximo y el mínimo de referencia


def applies(symbol: str) -> bool:
    """Solo el oro."""
    return symbol.upper().startswith("XAU")


def new_york(times: Sequence[int], offset: int | None = None) -> list[int]:
    """Horas del servidor pasadas a hora de Nueva York. `offset`: horas que el servidor va por delante de UTC, si se
    midieron."""
    utc = np.asarray(times, dtype=np.int64) - utc_offsets(np.asarray(times, dtype=np.int64), offset) * 3600
    return [int(t) - (4 if us_dst(int(t)) else 5) * 3600 for t in utc]


def entries(bars: Sequence[Bar], point: float, offset: int | None = None) -> dict[int, list[Setup]]:
    """Las entradas en las velas cerradas de M1 `bars`, por el índice de la vela en la que se entra."""
    if len(bars) < 2:
        return {}
    ny = new_york([b.time for b in bars], offset)
    sessions: dict[int, list[int]] = {}
    for i, t in enumerate(ny):
        if SESSION_HOURS[0] <= t // 3600 % 24 < SESSION_HOURS[1]:
            sessions.setdefault(t // DAY_SECONDS, []).append(i)
    reference = _Reference(bars, ny)
    found: dict[int, list[Setup]] = {}
    for day, session in sessions.items():
        levels = reference.before(day * DAY_SECONDS + SESSION_HOURS[0] * 3600)
        if levels is not None and (entry := _session_entry(bars, session, *levels, point)) is not None:
            found[entry[0]] = [entry[1]]
    return found


class _Reference:
    """Velas de M15 armadas con las de M1, para el máximo y el mínimo de antes de la sesión."""

    def __init__(self, bars: Sequence[Bar], ny: Sequence[int]) -> None:
        self.ends: list[int] = []
        self.highs: list[float] = []
        self.lows: list[float] = []
        for bar, t in zip(bars, ny, strict=True):
            start = t - t % REFERENCE_SECONDS
            if self.ends and self.ends[-1] == start + REFERENCE_SECONDS:
                self.highs[-1], self.lows[-1] = max(self.highs[-1], bar.high), min(self.lows[-1], bar.low)
            else:
                self.ends.append(start + REFERENCE_SECONDS)
                self.highs.append(bar.high)
                self.lows.append(bar.low)

    def before(self, session_start: int) -> tuple[float, float] | None:
        """(máximo, mínimo) de referencia con las velas cerradas antes de `session_start`, o None."""
        last = next((k for k in range(len(self.ends) - 1, -1, -1) if self.ends[k] <= session_start), None)
        if last is None:
            return None
        high = low = None
        for j in range(last - SWING, max(SWING - 1, last - _REFERENCE_LOOKBACK), -1):
            if high is None and _is_swing(self.highs, j, top=True):
                high = self.highs[j]
            if low is None and _is_swing(self.lows, j, top=False):
                low = self.lows[j]
            if high is not None and low is not None:
                return high, low
        return None


def _is_swing(values: Sequence[float], j: int, *, top: bool) -> bool:
    if j < SWING or j + SWING >= len(values):
        return False
    around = [*values[j - SWING : j], *values[j + 1 : j + 1 + SWING]]
    return all(values[j] > v for v in around) if top else all(values[j] < v for v in around)


def _session_entry(
    bars: Sequence[Bar], session: Sequence[int], high: float, low: float, point: float
) -> tuple[int, Setup] | None:
    """La entrada de una sesión, o None. Solo cuenta la primera ruptura y su primer cambio de estructura."""
    broken = next(((i, bars[i].high > high) for i in session if (bars[i].high > high) != (bars[i].low < low)), None)
    if broken is None:
        return None
    start, broke_high = broken
    side: Side = "short" if broke_high else "long"
    long = side == "long"
    after = [i for i in session if i >= start]
    for n, i in enumerate(after):
        stretch = range(start, i + 1)
        extreme = min(stretch, key=lambda j: bars[j].low) if long else max(stretch, key=lambda j: bars[j].high)
        swing = _last_swing(bars, extreme, i, long)
        if swing is None:
            continue
        level = bars[swing].high if long else bars[swing].low
        if not (bars[i].close > level if long else bars[i].close < level):
            continue
        return _order_block_entry(bars, side, extreme, swing, i, after[n + 1 :], point)
    return None


def _last_swing(bars: Sequence[Bar], extreme: int, now: int, long: bool) -> int | None:
    """Último máximo (en una compra) o mínimo de M1 antes del extremo, ya confirmado en la vela `now`."""
    values = [b.high for b in bars] if long else [b.low for b in bars]
    for j in range(extreme - 1, max(SWING - 1, extreme - _SWING_LOOKBACK), -1):
        if j + SWING < now and _is_swing(values, j, top=long):
            return j
    return None


def _order_block_entry(
    bars: Sequence[Bar], side: Side, extreme: int, swing: int, shift: int, rest: Sequence[int], point: float
) -> tuple[int, Setup] | None:
    long = side == "long"
    block = next(
        (
            j
            for j in range(extreme, swing - 1, -1)
            if (bars[j].close < bars[j].open if long else bars[j].close > bars[j].open)
        ),
        None,
    )
    if block is None:
        return None
    level = bars[block].open
    if not (level < bars[shift].close if long else level > bars[shift].close):
        return None
    edge = bars[extreme].low if long else bars[extreme].high
    for k in rest:
        bar, spread = bars[k], bars[k].spread * point
        if bar.low <= edge if long else bar.high + spread >= edge + bars[shift].spread * point:
            return None  # perdió el extremo antes de volver al order block
        if bar.low + spread <= level if long else bar.high >= level:
            setup = _setup(side, bar, edge if long else edge + bars[shift].spread * point, point)
            return None if setup is None else (k, setup)
    return None


def _setup(side: Side, bar: Bar, sl: float, point: float) -> Setup | None:
    """A mercado al cierre de `bar`: se compra al Ask y se vende al Bid."""
    entry = bar.close + bar.spread * point if side == "long" else bar.close
    risk = direction(side) * (entry - sl)
    if risk <= 0:
        return None
    sign = direction(side)
    tps = (entry + sign * BREAK_EVEN_R * risk, entry + sign * TARGET_R * risk)
    return Setup(SETUP, side, entry, sl, tps)
