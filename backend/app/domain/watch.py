"""Qué espera el agente de Pullback, RSI y Ruptura: el precio que tiene que alcanzar la vela que se está formando para
que al cerrar salga una señal.

Usa las reglas de `patterns` y se calcula al cerrar cada vela. Es aproximado: las EMA, el RSI y el ATR son los de la
última vela cerrada. Da también la tendencia de la temporalidad (`trend`), que se muestra en la esquina de la gráfica.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TypedDict

import numpy as np

from app.domain import indicators, patterns
from app.domain.models import SIDES, Bar, SetupKind, Side, direction
from app.domain.results import Trend, WatchItem

NAMES: dict[SetupKind, str] = {"pullback": "Pullback", "breakout": "Ruptura", "rsi": "RSI"}
TREND_WORDS = {1: "alcista", -1: "bajista"}


class _Expectation(TypedDict):
    level: float | None
    text: str
    short: str


@dataclass(frozen=True, slots=True)
class _Scene:
    """El mercado visto desde un lado, con las palabras que le corresponden."""

    bars: Sequence[Bar]
    ema: float
    rsi: float
    digits: int
    tf: str
    side: Side

    @property
    def up(self) -> bool:
        return self.side == "long"

    @property
    def candle(self) -> str:
        return "alcista" if self.up else "bajista"

    @property
    def hammer(self) -> str:
        return "martillo" if self.up else "estrella fugaz"

    @property
    def a_hammer(self) -> str:
        return f"{'un' if self.up else 'una'} {self.hammer}"

    @property
    def over(self) -> str:
        return "por encima" if self.up else "por debajo"

    @property
    def beyond(self) -> str:
        return ">" if self.up else "<"

    @property
    def confirm(self) -> str:
        return f"una vela de confirmación {self.candle} (envolvente o {self.a_hammer})"

    @property
    def rsi_limit(self) -> float:
        return patterns.RSI_LOW if self.up else patterns.RSI_HIGH

    def price(self, value: float) -> str:
        return f"{value:.{self.digits}f}"

    def close_for_rsi_limit(self, rising: bool) -> float:
        return rsi_close_for([b.close for b in self.bars], self.rsi_limit, rising, patterns.RSI_PERIOD)


def waiting_for(
    bars: Sequence[Bar], ind: patterns.Indicators, point: float, digits: int, tf: str = ""
) -> list[WatchItem]:
    """Qué espera cada lado de Pullback, RSI y Ruptura tras las velas cerradas `bars`."""
    if len(bars) < patterns.WARMUP + 2:
        return []
    atr, rsi = ind.atr[-1], ind.rsi[-1]
    if atr is None or rsi is None:
        return []
    pending = _pending(bars, ind, point)
    out: list[WatchItem] = []
    for side in SIDES:
        scene = _Scene(bars, ind.ema_fast[-1], rsi, digits, tf, side)
        blocked = _blocked(scene, ind.trend[-1], bars[-1].spread * point, atr)
        for kind in patterns.active_patterns():
            expected = blocked or _expected(scene, kind, pending.get((kind, side)))
            level = expected["level"]
            out.append(
                {
                    "agent": "patterns",
                    "setup": kind,
                    "name": NAMES[kind],
                    "tf": tf,
                    "side": side,
                    "wait": blocked is None,
                    "level": None if level is None else round(level, digits),
                    "text": expected["text"],
                    "short": expected["short"],
                }
            )
    return out


def _pending(bars: Sequence[Bar], ind: patterns.Indicators, point: float) -> dict[patterns.PatternKey, int]:
    """Patrones de las velas cerradas que aún puede confirmar la que se forma, con su vela más reciente. Repite la
    búsqueda de señales en las últimas velas para saber cuáles ya dieron su entrada."""
    n = len(bars)
    start = max(patterns.WARMUP, n - 4 * patterns.CONFIRM_BARS)
    used = {(entry.setup, entry.side): entry.bar for entry in patterns.entries(bars, ind, point, start)}
    closed = (i for i in patterns.confirmable(n) if i < n)
    return {key: i for i in closed for key in patterns.setups(bars, ind, i) if used.get(key, -1) < i}


def _blocked(scene: _Scene, trend: int, spread: float, atr: float) -> _Expectation | None:
    """Lo que impide los tres patrones en este lado: la tendencia o el spread."""
    up, tf = scene.up, scene.tf
    word = "Compras" if up else "Ventas"
    if trend != direction(scene.side):
        state = TREND_WORDS.get(trend)
        if state:
            averages = f"EMA20 {'bajo' if up else 'sobre'} la EMA50 y la EMA50 {'bajando' if up else 'subiendo'}"
            why, short = f"en {tf} la tendencia es {state} ({averages})", f"{tf} {state}"
        else:
            why = f"en {tf} no hay tendencia clara (las EMA20 y EMA50 no van en la misma dirección)"
            short = f"sin tendencia en {tf}"
        text = f"{word} no: {why}; solo opera a favor de la tendencia de su temporalidad."
        return {"level": None, "text": text, "short": short}
    if not patterns.affordable(spread, atr):
        text = (
            f"{word} no por ahora: el spread es el {_percent(spread / atr)} del ATR de {tf} (como mucho"
            f" el {_percent(patterns.MAX_SPREAD_ATR)})."
        )
        return {"level": None, "text": text, "short": "spread alto"}
    return None


def _percent(x: float) -> str:
    return f"{x * 100:.0f} %"


def _expected(scene: _Scene, kind: SetupKind, pattern_bar: int | None) -> _Expectation:
    if pattern_bar is not None:
        return _expected_confirmation(scene, kind, pattern_bar)
    if kind == "pullback":
        return _expected_pullback(scene)
    if kind == "breakout":
        return _expected_breakout(scene)
    return _expected_rsi(scene)


def _expected_confirmation(scene: _Scene, kind: SetupKind, pattern_bar: int) -> _Expectation:
    """El patrón ya está. El nivel es el cierre que lo mantiene en pie y, si la última vela fue en contra, la
    envuelve."""
    up, last = scene.up, scene.bars[-1]
    engulfs = last.close < last.open if up else last.close > last.open
    level, where = _valid_side(scene, kind, pattern_bar)
    if engulfs:
        level = max(level, last.open) if up else min(level, last.open)
        how = f"una envolvente {scene.candle} (cierre {scene.beyond} {scene.price(last.open)}) o {scene.a_hammer}"
    else:
        how = f"{scene.a_hammer} (mecha de al menos {patterns.HAMMER_WICK:g} veces el cuerpo)"
    ago = len(scene.bars) - pattern_bar
    text = (
        f"{NAMES[kind]} ya se dio hace {_bars(ago)}. Falta la vela de confirmación {scene.candle}, que cierre {where}:"
        f" {how}."
    )
    candlesticks = f"{'envolvente o ' if engulfs else ''}{scene.hammer}"
    short = f"confirmación: cierre {scene.beyond} {scene.price(level)} ({candlesticks})"
    return {"level": level, "text": text, "short": short}


def _bars(count: int) -> str:
    return f"{count} vela{'s' if count > 1 else ''}"


def _valid_side(scene: _Scene, kind: SetupKind, pattern_bar: int) -> tuple[float, str]:
    """(cierre que mantiene el patrón en pie, dónde es eso en palabras)."""
    if kind == "pullback":
        return scene.ema, f"{scene.over} de la EMA20 ({scene.price(scene.ema)})"
    if kind == "breakout":
        level = patterns.breakout_level(scene.bars, pattern_bar, scene.side)
        return level, f"{scene.over} de {scene.price(level)} (el nivel que rompió)"
    level = scene.close_for_rsi_limit(rising=scene.up)
    back = f"vuelve {'sobre' if scene.up else 'bajo'} {scene.rsi_limit:g}"
    return level, f"{scene.over} de {scene.price(level)} (el RSI(14), ahora {scene.rsi:.0f}, {back})"


def _expected_pullback(scene: _Scene) -> _Expectation:
    up, close, ema = scene.up, scene.bars[-1].close, scene.price(scene.ema)
    if close > scene.ema if up else close < scene.ema:
        text = (
            f"Que el precio {'baje' if up else 'suba'} a la EMA20 de {scene.tf} ({ema}) y {scene.confirm} cierre"
            f" de vuelta {scene.over} de ella (en esa vela o las 2 siguientes)."
        )
        short = f"{'baja' if up else 'sube'} a la EMA20 {ema} + confirmación"
    else:
        text = f"Que una vela toque la EMA20 ({ema}) y {scene.confirm} cierre {scene.over} de ella."
        short = f"toque de la EMA20 {ema} + confirmación"
    return {"level": scene.ema, "text": text, "short": short}


def _expected_breakout(scene: _Scene) -> _Expectation:
    level = patterns.breakout_level(scene.bars, len(scene.bars), scene.side)
    text = (
        f"Un cierre de {scene.tf} {scene.over} de {scene.price(level)} (el {'máximo' if scene.up else 'mínimo'} de las"
        f" últimas {patterns.BREAKOUT_LOOKBACK} velas) y {scene.confirm} en esa vela o las 2 siguientes, sin volver a"
        " cruzarlo."
    )
    return {"level": level, "text": text, "short": f"cierre {scene.beyond} {scene.price(level)} + confirmación"}


def _expected_rsi(scene: _Scene) -> _Expectation:
    up, target = scene.up, scene.rsi_limit
    level = scene.close_for_rsi_limit(rising=not up)
    text = (
        f"Que el RSI(14) (ahora {scene.rsi:.0f}) {'baje de' if up else 'suba de'} {target:g} (un cierre"
        f" {'por debajo' if up else 'por encima'} de {scene.price(level)}) y luego {scene.confirm} lo devuelva"
        f" {'sobre' if up else 'bajo'} {target:g}."
    )
    sign = "<" if up else ">"
    short = f"RSI(14) {sign} {target:g}: cierre {sign} {scene.price(level)} + confirmación"
    return {"level": level, "text": text, "short": short}


def trend(
    bars: Sequence[Bar], ind: patterns.Indicators, digits: int, tf: str = "", searching: bool = True
) -> Trend | None:
    """Tendencia en la última vela cerrada. Con `searching`, el texto dice también qué buscan por eso los patrones; sin
    él, solo la tendencia (temporalidades en las que no se opera, o con la casilla apagada)."""
    n, k = len(bars), patterns.TREND_SLOPE_BARS
    if n < patterns.WARMUP or n <= k:
        return None
    current = ind.trend[-1]
    count = 1
    while count < n and ind.trend[-1 - count] == current:
        count += 1
    fast, slow, before = ind.ema_fast[-1], ind.ema_slow[-1], ind.ema_slow[-1 - k]
    rising = "sube" if slow > before else ("baja" if slow < before else "no se mueve")
    averages = (
        f"la EMA20 ({fast:.{digits}f}) está {'sobre' if fast > slow else 'bajo'} la EMA50 ({slow:.{digits}f}) y"
        f" la EMA50 {rising} respecto a hace {k} velas ({before:.{digits}f})"
    )
    since = f"Así desde hace {_bars(count)} de {tf}."
    if current:
        text = f"{TREND_WORDS[current].capitalize()} en {tf}: {averages}. {since}"
        search = f" Pullback, RSI y Ruptura solo buscan {'compras' if current == 1 else 'ventas'} en {tf}."
    else:
        text = (
            f"Sin tendencia en {tf}: {averages}; para alcista la EMA20 tiene que estar sobre la EMA50 y la EMA50"
            f" subiendo (al revés, bajista). {since}"
        )
        search = f" Pullback, RSI y Ruptura no buscan entradas en {tf}."
    return {
        "dir": current,
        "bars": count,
        "fast": round(fast, digits),
        "slow": round(slow, digits),
        "slow_before": round(before, digits),
        "text": text + (search if searching else ""),
    }


def rsi_close_for(closes: Sequence[float], target: float, rising: bool, period: int) -> float:
    """Cierre de la vela siguiente con el que el RSI llegaría a `target`: subiendo, el mínimo para quedar en `target` o
    más; bajando, el máximo para quedar por debajo."""
    changes = np.diff(np.array(closes, dtype=float), prepend=closes[0])
    gain = indicators.wilder(np.maximum(changes, 0), period)[-1]
    loss = indicators.wilder(np.maximum(-changes, 0), period)[-1]
    ratio = target / (100 - target)
    if rising:
        return float(closes[-1] + max((period - 1) * (ratio * loss - gain), 0.0))
    return float(closes[-1] - max((period - 1) * (gain / ratio - loss), 0.0))
