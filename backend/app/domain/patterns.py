"""Pullback, RSI y Ruptura: los patrones, su vela de confirmación y cuántas veces acertaron en el historial.

Todo sale de velas ya cerradas, así una señal no aparece y desaparece mientras la vela se forma. Dos pasos, en la misma
temporalidad:

1. Patrón (`setups`), solo a favor de la tendencia de esa temporalidad (`trend_of`):
   - Pullback: el precio toca la EMA20;
   - RSI: el RSI(14) baja de RSI_LOW en compras o sube de RSI_HIGH en ventas. Es un retroceso fuerte: a favor de la
     tendencia casi nunca llega a 30 o 70;
   - Ruptura: la vela cierra más allá del máximo o mínimo de las BREAKOUT_LOOKBACK anteriores.
2. Vela de confirmación (`confirmation`): la del patrón o una de las siguientes, con el patrón aún en pie (`holds`). Se
   entra a su cierre y cada patrón da como mucho una entrada.

Las velas son de precio Bid: las compras entran al Ask (Bid + spread) y las ventas salen al Ask. No se entra si el
spread pasa de MAX_SPREAD_ATR × ATR, porque se comería el TP.
"""

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple

from app.domain import exits, indicators
from app.domain.models import Bar, Setup, SetupKind, Side, direction

EMA_FAST = 20
EMA_SLOW = 50
RSI_PERIOD = 14
ATR_PERIOD = 14
BREAKOUT_LOOKBACK = 20
HORIZON = 40  # velas que se esperan al TP o SL en el historial
WARMUP = EMA_SLOW + 10  # velas necesarias antes de buscar señales

PATTERNS: tuple[SetupKind, ...] = ("pullback", "rsi", "breakout")
TIMEFRAMES = ("M15", "M30", "H1")
RSI_ON = True
RSI_LOW, RSI_HIGH = 40.0, 60.0
TREND_SLOPE_BARS = 5  # la EMA50 sube o baja respecto a 5 velas antes
CONFIRM_BARS = 3  # la vela del patrón o una de las 2 siguientes
HAMMER_WICK = 2.0  # martillo o estrella fugaz: mecha de al menos 2 veces el cuerpo
MAX_SPREAD_ATR = 0.10

Candlestick = Literal["engulfing", "hammer"]
CONFIRM_NAMES: dict[tuple[Candlestick, Side], str] = {
    ("engulfing", "long"): "envolvente alcista",
    ("engulfing", "short"): "envolvente bajista",
    ("hammer", "long"): "martillo",
    ("hammer", "short"): "estrella fugaz",
}
SETUP_NAMES: dict[str, str] = {
    "pullback": "Pullback en tendencia",
    "rsi": "Reversión RSI",
    "breakout": "Ruptura de rango",
    "ob": "Order Block",
    "fvg": "FVG",
    "ict": "ICT del oro",
    "caja": "La Caja de las 9:30",
    "apertura935": "Scalping de las 9:35",
    "rsi_soporte": "RSI con soporte",
    "ema_pullback": "EMA 50 y pullback",
    "ema_pivotes": "EMA 50 y pivotes",
}

PatternKey = tuple[SetupKind, Side]


@dataclass(frozen=True, slots=True)
class Indicators:
    """Indicadores de cada vela. `trend`: +1 alcista, -1 bajista, 0 sin tendencia."""

    ema_fast: list[float]
    ema_slow: list[float]
    rsi: list[float | None]
    atr: list[float | None]
    trend: list[int]


class Entry(NamedTuple):
    """Patrón confirmado en la vela `bar`."""

    bar: int
    setup: SetupKind
    side: Side
    candlestick: Candlestick


def active_patterns() -> tuple[SetupKind, ...]:
    return PATTERNS if RSI_ON else ("pullback", "breakout")


def trend_of(ema_fast: Sequence[float], ema_slow: Sequence[float]) -> list[int]:
    """Alcista con la EMA20 sobre la EMA50 y la EMA50 subiendo respecto a TREND_SLOPE_BARS velas antes; bajista, al
    revés; si no, sin tendencia."""
    out = [0] * len(ema_fast)
    for i in range(TREND_SLOPE_BARS, len(ema_fast)):
        if ema_fast[i] > ema_slow[i] > ema_slow[i - TREND_SLOPE_BARS]:
            out[i] = 1
        elif ema_fast[i] < ema_slow[i] < ema_slow[i - TREND_SLOPE_BARS]:
            out[i] = -1
    return out


def compute_indicators(bars: Sequence[Bar]) -> Indicators:
    closes = [b.close for b in bars]
    fast, slow = indicators.ema(closes, EMA_FAST), indicators.ema(closes, EMA_SLOW)
    return Indicators(
        ema_fast=fast,
        ema_slow=slow,
        rsi=indicators.rsi(closes, RSI_PERIOD),
        atr=indicators.atr(bars, ATR_PERIOD),
        trend=trend_of(fast, slow),
    )


def affordable(spread: float, atr: float) -> bool:
    """El coste de todas las señales del bot: el spread, en precio, es como mucho MAX_SPREAD_ATR × ATR."""
    return spread <= MAX_SPREAD_ATR * atr


def breakout_level(bars: Sequence[Bar], i: int, side: Side) -> float:
    """Máximo (compras) o mínimo (ventas) de las BREAKOUT_LOOKBACK velas anteriores a la vela `i`."""
    window = bars[i - BREAKOUT_LOOKBACK : i]
    return max(b.high for b in window) if side == "long" else min(b.low for b in window)


def setups(bars: Sequence[Bar], ind: Indicators, i: int) -> list[PatternKey]:
    """Patrones de la vela cerrada `i` a favor de la tendencia, aún sin la vela de confirmación."""
    if i < WARMUP or ind.atr[i] is None or not ind.trend[i]:
        return []
    up = ind.trend[i] > 0
    side: Side = "long" if up else "short"
    bar, ema, rsi = bars[i], ind.ema_fast[i], ind.rsi[i]
    level = breakout_level(bars, i, side)
    found: list[PatternKey] = []
    if bar.low <= ema if up else bar.high >= ema:
        found.append(("pullback", side))
    if RSI_ON and rsi is not None and (rsi < RSI_LOW if up else rsi > RSI_HIGH):
        found.append(("rsi", side))
    if bar.close > level if up else bar.close < level:
        found.append(("breakout", side))
    return found


def confirmation(bars: Sequence[Bar], j: int, side: Side) -> Candlestick | None:
    """Tipo de vela de confirmación de la vela cerrada `j`, o None.

    En compras, una vela alcista envolvente (su cuerpo envuelve el de la anterior, bajista) o martillo (mecha inferior
    larga y cierre en el tercio superior). En ventas, al revés."""
    bar, previous = bars[j], bars[j - 1]
    size, body = bar.high - bar.low, abs(bar.close - bar.open)
    if size <= 0:
        return None
    if side == "long":
        if bar.close <= bar.open:
            return None
        engulfing = previous.close < previous.open and bar.close >= previous.open and bar.open <= previous.close
        hammer = bar.open - bar.low >= HAMMER_WICK * body and bar.close >= bar.low + size * 2 / 3
    else:
        if bar.close >= bar.open:
            return None
        engulfing = previous.close > previous.open and bar.close <= previous.open and bar.open >= previous.close
        hammer = bar.high - bar.open >= HAMMER_WICK * body and bar.close <= bar.high - size * 2 / 3
    if engulfing:
        return "engulfing"
    return "hammer" if hammer else None


def holds(bars: Sequence[Bar], ind: Indicators, j: int, key: PatternKey, i: int) -> bool:
    """En la vela cerrada `j`, el patrón de la vela `i` sigue en pie: la tendencia a favor y el precio del lado bueno de
    la EMA20 o del nivel roto. El RSI tiene que haber vuelto, así que necesita una vela posterior."""
    setup, side = key
    if ind.trend[j] != direction(side):
        return False
    up, close = side == "long", bars[j].close
    if setup == "rsi":
        rsi = ind.rsi[j]
        return j > i and rsi is not None and (rsi >= RSI_LOW if up else rsi <= RSI_HIGH)
    level = ind.ema_fast[j] if setup == "pullback" else breakout_level(bars, i, side)
    return close > level if up else close < level


def confirmable(j: int) -> range:
    """Velas cuyo patrón puede confirmar la vela `j`."""
    return range(max(WARMUP, j - CONFIRM_BARS + 1), j + 1)


def _confirmed(
    bars: Sequence[Bar],
    ind: Indicators,
    j: int,
    used: Mapping[PatternKey, int],
    found_at: dict[int, list[PatternKey]],
) -> list[Entry]:
    """Entradas al cierre de la vela `j`. `used`: última vela de confirmación de cada patrón, para que dé como mucho una
    entrada; `found_at`: los patrones ya buscados de cada vela."""
    out: dict[PatternKey, Entry] = {}
    for i in confirmable(j):
        if i not in found_at:
            found_at[i] = setups(bars, ind, i)
        for key in found_at[i]:
            if used.get(key, -1) >= i or key in out or not holds(bars, ind, j, key, i):
                continue
            candlestick = confirmation(bars, j, key[1])
            if candlestick is not None:
                out[key] = Entry(j, *key, candlestick)
    return list(out.values())


def entries(bars: Sequence[Bar], ind: Indicators, point: float, start: int = WARMUP) -> Iterator[Entry]:
    """Patrones confirmados desde la vela `start` y con un spread asumible. Uno descartado por el spread puede confirmar
    en otra vela."""
    used: dict[PatternKey, int] = {}
    found_at: dict[int, list[PatternKey]] = {}
    for j in range(start, len(bars)):
        atr = ind.atr[j]
        if atr is None:
            continue
        for entry in _confirmed(bars, ind, j, used, found_at):
            if affordable(bars[j].spread * point, atr):
                used[(entry.setup, entry.side)] = j
                yield entry


def trade_levels(bar: Bar, atr: float, side: Side, point: float) -> exits.Ladder:
    """Niveles de una señal en el cierre de `bar`: se compra al Ask y se vende al Bid."""
    return exits.plan(side, bar.close + bar.spread * point if side == "long" else bar.close, atr)


def scan(bars: Sequence[Bar], ind: Indicators, point: float) -> dict[int, list[Setup]]:
    """Todas las señales del historial, por el índice de su vela de confirmación."""
    found: dict[int, list[Setup]] = defaultdict(list)
    for j, setup, side, candlestick in entries(bars, ind, point):
        atr = ind.atr[j]
        if atr is not None:
            _, entry, sl, tps = trade_levels(bars[j], atr, side, point)
            found[j].append(Setup(setup, side, entry, sl, tuple(tps), confirm=CONFIRM_NAMES[(candlestick, side)]))
    return found


def outcome(
    side: Side, sl: float, tp: float, later_bars: Sequence[Bar], point: float
) -> tuple[Literal["won", "lost"] | None, int | None]:
    """Qué toca primero el precio tras la entrada, y la hora de esa vela; (None, None) si aún nada. Si una vela toca los
    dos cuenta como pérdida: no se sabe cuál fue antes."""
    long = side == "long"
    for bar in later_bars:
        cost = 0.0 if long else bar.spread * point
        high, low = bar.high + cost, bar.low + cost
        if low <= sl if long else high >= sl:
            return "lost", bar.time
        if high >= tp if long else low <= tp:
            return "won", bar.time
    return None, None


def track_record(
    bars: Sequence[Bar], found: Mapping[int, Sequence[Setup]], point: float
) -> dict[PatternKey, tuple[int, int]]:
    """Por patrón y lado: (veces que llegó a TP1 antes que al SL, casos). Los que no tocan nada en HORIZON velas cuentan
    como fallo; los demasiado recientes para saberlo, no cuentan."""
    wins: dict[PatternKey, int] = defaultdict(int)
    cases: dict[PatternKey, int] = defaultdict(int)
    for i, signals in found.items():
        future = bars[i + 1 : i + 1 + HORIZON]
        for signal in signals:
            result, _ = outcome(signal.side, signal.sl, signal.tps[0], future, point)
            if result is None and len(future) < HORIZON:
                continue
            key = (signal.setup, signal.side)
            cases[key] += 1
            wins[key] += result == "won"
    return {key: (wins[key], total) for key, total in cases.items()}
