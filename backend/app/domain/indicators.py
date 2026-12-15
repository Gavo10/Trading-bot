"""Indicadores técnicos. Todos son recursivos: cada valor depende de los anteriores.

Hay dos medias de Wilder a propósito. Son la misma fórmula, pero agrupan las operaciones de otra forma y difieren en los
últimos decimales, lo bastante para cambiar de lado una comparación con un umbral:
- `_smoothed`: la del RSI y el ATR de las señales;
- `wilder`: la del ADX, el ATR de M1 del perfil de Telegram y el cierre que llevaría el RSI a un nivel.
"""

from collections.abc import Sequence
from itertools import pairwise

import numpy as np
from numpy.typing import NDArray

from app.domain.models import Bar

FloatArray = NDArray[np.float64]


def ema(values: Sequence[float], period: int) -> list[float]:
    """Media móvil exponencial; empieza en el primer valor."""
    k = 2 / (period + 1)
    out: list[float] = []
    for value in values:
        out.append(value if not out else out[-1] + k * (value - out[-1]))
    return out


def _smoothed(values: Sequence[float], period: int) -> list[float | None]:
    """Media de Wilder con None hasta tener `period` valores."""
    out: list[float | None] = [None] * len(values)
    average = 0.0
    for i, value in enumerate(values):
        if i < period:
            average += value / period
            if i < period - 1:
                continue
        else:
            average = (average * (period - 1) + value) / period
        out[i] = average
    return out


def wilder(values: FloatArray, period: int) -> FloatArray:
    """Media de Wilder con NaN hasta tener `period` valores."""
    out = np.full(len(values), np.nan)
    if len(values) < period:
        return out
    average = float(values[:period].mean())
    out[period - 1] = average
    for i, value in enumerate(values[period:].tolist(), start=period):
        average += (value - average) / period
        out[i] = average
    return out


def _strength(gain: float | None, loss: float | None) -> float | None:
    if gain is None or loss is None:
        return None
    return 100.0 if loss == 0 else 100 - 100 / (1 + gain / loss)


def rsi(closes: Sequence[float], period: int) -> list[float | None]:
    if not closes:
        return []
    changes = [current - previous for previous, current in pairwise(closes)]
    gains = _smoothed([max(change, 0.0) for change in changes], period)
    losses = _smoothed([max(-change, 0.0) for change in changes], period)
    return [None, *map(_strength, gains, losses)]


def true_ranges(bars: Sequence[Bar]) -> list[float]:
    """Recorrido de cada vela, contando el salto desde el cierre anterior."""
    if not bars:
        return []
    out = [bars[0].high - bars[0].low]
    for previous, bar in pairwise(bars):
        close = previous.close
        out.append(max(bar.high - bar.low, abs(bar.high - close), abs(bar.low - close)))
    return out


def atr(bars: Sequence[Bar], period: int) -> list[float | None]:
    return _smoothed(true_ranges(bars), period)


def adx(bars: Sequence[Bar], period: int) -> FloatArray:
    """Fuerza de la tendencia, sin su dirección. NaN hasta tener velas suficientes."""
    if not bars:
        return np.empty(0)
    high = np.array([b.high for b in bars], dtype=float)
    low = np.array([b.low for b in bars], dtype=float)
    up, down = np.diff(high, prepend=high[0]), -np.diff(low, prepend=low[0])
    plus = np.where((up > down) & (up > 0), up, 0.0)
    minus = np.where((down > up) & (down > 0), down, 0.0)
    average_range = wilder(np.array(true_ranges(bars)), period)
    with np.errstate(divide="ignore", invalid="ignore"):
        plus_index = 100 * wilder(plus, period) / average_range
        minus_index = 100 * wilder(minus, period) / average_range
        strength = 100 * abs(plus_index - minus_index) / (plus_index + minus_index)
    out = np.full(len(bars), np.nan)
    valid = np.flatnonzero(~np.isnan(strength))
    if len(valid):
        out[valid[0] :] = wilder(strength[valid[0] :], period)
    return out
