"""Perfil de las señales de Telegram: en qué parecen basarse y cuánto aciertan frente al azar.

De cada señal se miran las condiciones del mercado en la última vela de M1 cerrada antes del mensaje (TRAITS) y se
comparan con momentos al azar a la misma hora del día:
- estilo: los rasgos que aparecen mucho más, o mucho menos, que al azar (|z| de al menos STYLE_Z);
- ventaja: qué parte llega a TP1 antes que al SL, frente a entrar al azar con las mismas distancias.
"""

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from app.domain import indicators, levels, patterns, zones
from app.domain.broker_time import IntArray, utc_offsets
from app.domain.indicators import FloatArray
from app.domain.models import DAY_SECONDS, TIMEFRAME_SECONDS, Bar, ChannelSignal, Side, direction
from app.domain.results import Profile, ReceivedSignal, StoredMessage
from app.domain.telegram_parser import TelegramSignal, parse

TRAITS = {
    "vwap": "Del lado del VWAP",
    "impulso": "A favor del impulso de los últimos 15 min",
    "zona_m15": "Junto a una zona OB/FVG de M15 a favor",
    "lejos_ema20": "A más de 1 ATR de la EMA20 de M5",
    "adx_bajo": "ADX de M5 de 22 o menos",
    "tendencia_m5": "A favor de la tendencia de M5",
    "barrido": "Tras un barrido de liquidez en contra (30 velas)",
    "londres": "Sesión de Londres (7-12 UTC)",
    "ny": "Sesión de Nueva York (12-17 UTC)",
}
STYLE_Z = 2.5
RANDOM_PER_SIGNAL = 5
HORIZON = 240  # velas de M1 para ver si llega a TP1 antes que al SL: 4 horas
ZONE_DAYS = 3
SWING = 3  # velas a cada lado de un swing

_MIN_SIGNALS = 10
_SEED = 7
_PERIOD = 14  # ATR y ADX
_WARMUP = 30  # velas de M1 antes de la primera con todos sus rasgos
_M5_WARMUP = 50
_MIN_ZONE_BARS = 60
_MAX_MESSAGE_GAP = 600


# ---------- Señales ----------


def _price_range(zone: Sequence[float]) -> tuple[float, float]:
    return min(zone), max(zone)


def signals_from_messages(messages: Iterable[StoredMessage]) -> list[ChannelSignal]:
    """Señales completas del historial de mensajes, con zona, de la más antigua a la más reciente. Una por mensaje: las
    ediciones no se repiten."""
    seen, out = set(), []
    for message in sorted(messages, key=lambda m: m.get("fecha", "")):
        parsed = parse(message.get("texto"))
        key = (message.get("canal"), message.get("id"))
        if not isinstance(parsed, TelegramSignal) or not parsed.zone or not parsed.sl or key in seen:
            continue
        seen.add(key)
        out.append(
            ChannelSignal(
                utc=int(datetime.fromisoformat(message["fecha"]).timestamp()),
                side=parsed.side,
                sl=parsed.sl,
                tps=parsed.tps,
                zone=parsed.zone,
                channel=message.get("canal") or "",
            )
        )
    return out


def signals_from_book(items: Iterable[ReceivedSignal]) -> list[ChannelSignal]:
    """Las señales completas que ha recibido el agente de Telegram, con zona."""
    out = []
    for item in items:
        zone, sl, tps, posted = item.get("zone"), item.get("sl"), item.get("tps"), item.get("posted")
        if zone and sl and tps and posted:
            out.append(
                ChannelSignal(
                    utc=int(posted),
                    side=item["side"],
                    sl=float(sl),
                    tps=tuple(float(tp) for tp in tps),
                    zone=_price_range(zone),
                    channel=item.get("channel") or "",
                )
            )
    return out


def unique_signals(signals: Iterable[ChannelSignal]) -> list[ChannelSignal]:
    """Sin repetir: la misma señal puede venir del historial de mensajes y del agente. Son la misma si coinciden el
    lado, el SL y el TP1 en el mismo cuarto de hora; vale la última."""
    quarter = TIMEFRAME_SECONDS["M15"]
    return list({(s.side, round(s.sl, 1), round(s.tps[0], 1), s.utc // quarter): s for s in signals}.values())


# ---------- Mercado ----------


@dataclass(frozen=True, slots=True)
class MinuteIndicators:
    """Por vela cerrada de M1. Las medias y el ADX son los de la última vela de M5 cerrada; `swing_low` y `swing_high`,
    el último swing confirmado que se conocía al abrir la vela. NaN si aún no hay dato."""

    time: IntArray
    high: FloatArray
    low: FloatArray
    close: FloatArray
    atr: FloatArray
    vwap: FloatArray
    m5_ema20: FloatArray
    m5_ema50: FloatArray
    m5_adx: FloatArray
    utc_hour: IntArray
    swing_low: FloatArray
    swing_high: FloatArray


def _daily_vwap(time: IntArray, typical: FloatArray, volume: FloatArray) -> FloatArray:
    """Precio medio ponderado por volumen desde el comienzo de cada día del servidor."""
    out = np.empty(len(time))
    days = np.unique(time // DAY_SECONDS, return_index=True)[1].tolist()
    for start, end in zip(days, [*days[1:], len(time)], strict=True):
        traded = np.cumsum(typical[start:end] * volume[start:end])
        out[start:end] = traded / np.maximum(np.cumsum(volume[start:end]), 1)
    return out


def _last_swing(pivots: Sequence[levels.Pivot], kind: int, count: int) -> FloatArray:
    """Precio del último swing de ese tipo conocido al abrir cada vela: se confirma SWING velas después."""
    out = np.full(count, np.nan)
    known = [(p.bar + SWING + 1, p.price) for p in pivots if p.kind == kind]
    ends = [start for start, _ in known[1:]] + [count]
    for (start, price), end in zip(known, ends, strict=False):
        out[start:end] = price
    return out


def _m5_context(m1_time: IntArray, m5: Sequence[Bar], values: FloatArray) -> FloatArray:
    """`values`, una por vela de M5, en cada vela de M1: la de la última de M5 cerrada al cierre de la de M1."""
    if not m5:
        return np.full(len(m1_time), np.nan)
    closes_at = np.array([b.time for b in m5], dtype=np.int64) + TIMEFRAME_SECONDS["M5"]
    index = np.searchsorted(closes_at, m1_time + TIMEFRAME_SECONDS["M1"], side="right") - 1
    return np.where(index >= _M5_WARMUP, values[np.clip(index, 0, None)], np.nan)


def minute_indicators(m1: Sequence[Bar], m5: Sequence[Bar], measured_offset: int | None = None) -> MinuteIndicators:
    time = np.array([b.time for b in m1], dtype=np.int64)
    high = np.array([b.high for b in m1], dtype=float)
    low = np.array([b.low for b in m1], dtype=float)
    close = np.array([b.close for b in m1], dtype=float)
    volume = np.array([b.volume for b in m1], dtype=float)
    m5_closes, pivots = [b.close for b in m5], levels.swings(m1, SWING)
    return MinuteIndicators(
        time=time,
        high=high,
        low=low,
        close=close,
        atr=indicators.wilder(np.array(indicators.true_ranges(m1)), _PERIOD),
        vwap=_daily_vwap(time, (high + low + close) / 3, volume),
        m5_ema20=_m5_context(time, m5, np.array(indicators.ema(m5_closes, 20))),
        m5_ema50=_m5_context(time, m5, np.array(indicators.ema(m5_closes, 50))),
        m5_adx=_m5_context(time, m5, indicators.adx(m5, _PERIOD)),
        utc_hour=(time - utc_offsets(time, measured_offset) * 3600) // 3600 % 24,
        swing_low=_last_swing(pivots, -1, len(m1)),
        swing_high=_last_swing(pivots, 1, len(m1)),
    )


class _Market:
    """Indicadores de M1 y zonas OB/FVG de M15, todas sin filtrar, para consultar los rasgos de cada vela."""

    def __init__(
        self, m1: Sequence[Bar], m5: Sequence[Bar], m15: Sequence[Bar], point: float, measured_offset: int | None
    ) -> None:
        self.ind = minute_indicators(m1, m5, measured_offset)
        self._m1, self._point, self._offset = m1, point, measured_offset
        found = zones.find_zones(m15, "M15", min_checks=0) if len(m15) > _MIN_ZONE_BARS else []
        self._zones = sorted(found, key=lambda z: z.start)
        self._zone_starts = [z.start for z in self._zones]

    def traits(self, i: int, side: Side, zone: tuple[float, float] | None = None) -> dict[str, bool]:
        """Rasgos de la vela `i` para una entrada en `zone`, o junto a su cierre si no se da."""
        ind, sign = self.ind, direction(side)
        close, atr, hour = ind.close[i], ind.atr[i], ind.utc_hour[i]
        return {
            "vwap": bool(sign * (close - ind.vwap[i]) > 0),
            "impulso": bool(i >= 15 and sign * (close - ind.close[i - 15]) > 0),
            "zona_m15": self._near_zone(i, side, zone or (close - 0.5 * atr, close + 0.5 * atr)),
            "lejos_ema20": bool(abs(close - ind.m5_ema20[i]) > atr),
            "adx_bajo": bool(ind.m5_adx[i] <= 22),
            "tendencia_m5": bool(sign * (ind.m5_ema20[i] - ind.m5_ema50[i]) > 0),
            "barrido": self._swept(i, side),
            "londres": bool(7 <= hour < 12),
            "ny": bool(12 <= hour < 17),
        }

    def _near_zone(self, i: int, side: Side, entry: tuple[float, float]) -> bool:
        """Hay una zona vigente a favor a menos de medio ATR de la entrada."""
        time, margin = int(self.ind.time[i]), 0.5 * self.ind.atr[i]
        first = bisect_left(self._zone_starts, time - ZONE_DAYS * DAY_SECONDS)
        last = bisect_right(self._zone_starts, time)
        return any(
            zone.side == side
            and zone.known <= time + TIMEFRAME_SECONDS["M1"]
            and (zone.end is None or zone.end > time)
            and bool(zone.bottom <= entry[1] + margin and zone.top >= entry[0] - margin)
            for zone in self._zones[first:last]
        )

    def _swept(self, i: int, side: Side) -> bool:
        """En las últimas 30 velas el precio perforó el último mínimo (en compras) o máximo (en ventas) relevante."""
        window = slice(max(0, i - 29), i + 1)
        if side == "long":
            return bool((self.ind.low[window] < self.ind.swing_low[window]).any())
        return bool((self.ind.high[window] > self.ind.swing_high[window]).any())

    def is_valid(self, i: int) -> bool:
        ind = self.ind
        return i >= _WARMUP and not (np.isnan(ind.atr[i]) or np.isnan(ind.m5_adx[i]) or np.isnan(ind.m5_ema50[i]))

    def bar_before(self, utc: int) -> int | None:
        """Última vela de M1 cerrada antes de un mensaje, o None si el mercado estaba cerrado o le faltan datos."""
        times = self.ind.time
        server = utc + int(utc_offsets(np.array([utc]), self._offset)[0]) * 3600
        i = int(np.searchsorted(times, server - TIMEFRAME_SECONDS["M1"], side="right")) - 1
        return i if i >= 0 and server - times[i] < _MAX_MESSAGE_GAP and self.is_valid(i) else None

    def outcome(self, i: int, side: Side, sl: float, tp1: float) -> Literal["won", "lost"] | None:
        """Qué toca antes entrando a mercado al cierre de la vela `i`."""
        return patterns.outcome(side, sl, tp1, self._m1[i + 1 : i + 1 + HORIZON], self._point)[0]


# ---------- Perfil ----------


@dataclass(frozen=True, slots=True)
class _Match:
    """Una señal en su vela de M1, con las distancias de su SL y su TP1 en ATR."""

    bar: int
    side: Side
    traits: dict[str, bool]
    outcome: Literal["won", "lost"] | None
    sl_atr: float
    tp1_atr: float


def _match(market: _Market, signal: ChannelSignal) -> _Match | None:
    i = market.bar_before(signal.utc)
    if i is None:
        return None
    close, atr, tp1 = market.ind.close[i], market.ind.atr[i], signal.tps[0]
    return _Match(
        bar=i,
        side=signal.side,
        traits=market.traits(i, signal.side, signal.zone),
        outcome=market.outcome(i, signal.side, signal.sl, tp1),
        sl_atr=abs(close - signal.sl) / atr,
        tp1_atr=abs(tp1 - close) / atr,
    )


def _random_matches(market: _Market, matches: Sequence[_Match]) -> list[_Match]:
    """RANDOM_PER_SIGNAL momentos al azar por señal, a su misma hora y con sus mismas distancias."""
    ind = market.ind
    rng = np.random.default_rng(_SEED)  # la misma muestra en cada cálculo
    candidates = np.array([i for i in range(_WARMUP, len(ind.time) - HORIZON) if market.is_valid(i)])
    by_hour: list[NDArray[np.int64]] = [candidates[ind.utc_hour[candidates] == hour] for hour in range(24)]
    out = []
    for match in matches:
        pool = by_hour[int(ind.utc_hour[match.bar])]
        if not len(pool):
            continue
        sign = direction(match.side)
        for i in rng.choice(pool, RANDOM_PER_SIGNAL).tolist():
            close, atr = ind.close[i], ind.atr[i]
            sl, tp1 = close - sign * match.sl_atr * atr, close + sign * match.tp1_atr * atr
            traits, outcome = market.traits(i, match.side), market.outcome(i, match.side, sl, tp1)
            out.append(_Match(i, match.side, traits, outcome, match.sl_atr, match.tp1_atr))
    return out


def _z(p1: float, n1: int, p2: float, n2: int) -> float:
    """Prueba z de dos proporciones."""
    if not n1 or not n2:
        return 0.0
    p = (p1 * n1 + p2 * n2) / (n1 + n2)
    error: float = (p * (1 - p) * (1 / n1 + 1 / n2)) ** 0.5
    return (p1 - p2) / error if error else 0.0


def _tp1_rate(matches: Sequence[_Match]) -> float | None:
    known = [m.outcome == "won" for m in matches if m.outcome]
    return round(float(np.mean(known)), 3) if known else None


def _share(matches: Sequence[_Match], trait: str) -> float:
    return float(np.mean([m.traits[trait] for m in matches])) if matches else 0.0


def build(
    signals: Iterable[ChannelSignal],
    m1: Sequence[Bar],
    m5: Sequence[Bar],
    m15: Sequence[Bar],
    point: float,
    measured_offset: int | None = None,
) -> Profile:
    """Perfil de las señales con las velas cerradas de cada temporalidad. Con menos de 10 señales situadas en el
    historial (`matched`) no se calcula nada más."""
    market = _Market(m1, m5, m15, point, measured_offset)
    unique = unique_signals(signals)
    matches = [match for signal in unique if (match := _match(market, signal))]
    profile: Profile = {
        "signals": len(unique),
        "matched": len(matches),
        "traits": [],
        "style": [],
        "tp1_rate": None,
        "random_tp1_rate": None,
        "from": None,
        "to": None,
    }
    if len(matches) < _MIN_SIGNALS:
        return profile
    random = _random_matches(market, matches)
    bars = [m.bar for m in matches]
    profile["from"], profile["to"] = int(market.ind.time[min(bars)]), int(market.ind.time[max(bars)])
    profile["tp1_rate"], profile["random_tp1_rate"] = _tp1_rate(matches), _tp1_rate(random)
    profile["tp1_known"] = sum(m.outcome is not None for m in matches)
    for key, name in TRAITS.items():
        ours, theirs = _share(matches, key), _share(random, key)
        z = _z(ours, len(matches), theirs, len(random))
        shares = round(ours, 3), round(theirs, 3)
        profile["traits"].append(
            {"key": key, "name": name, "telegram": shares[0], "random": shares[1], "z": round(z, 2)}
        )
        if abs(z) >= STYLE_Z:
            profile["style"].append(
                {"key": key, "name": name, "more": z > 0, "telegram": shares[0], "random": shares[1]}
            )
    return profile
