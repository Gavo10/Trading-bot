"""Velas sintéticas deterministas: la misma entrada para el código original y para el nuevo.

Solo usan `random.Random.random()`, cuya secuencia Python garantiza entre versiones, y operaciones básicas, sin
funciones de la librería matemática del sistema. Las horas son las del servidor del broker. Alternan tendencias, rangos
e impulsos con volumen para que aparezcan todas las señales, y encarecen el spread en algunas horas para que unas
cuantas se descarten por coste.
"""

import random
from dataclasses import dataclass
from functools import cache
from typing import Any

Candle = dict[str, Any]

M1, M5, M15, M30, H1, H4 = 60, 300, 900, 1800, 3600, 14400
DAY = 86400
MONDAY = 1_767_571_200  # lunes 5 de enero de 2026, 00:00
DST_WEEK = 1_772_668_800  # jueves 5 de marzo de 2026: incluye el cambio de hora de EE. UU. del día 8
_STEPS_PER_CANDLE = 6


@dataclass(frozen=True)
class Market:
    """Símbolo inventado con el tamaño de precio de uno real."""

    name: str
    digits: int
    price: float
    volatility: float  # movimiento típico de una vela de M5
    spread: int  # en puntos
    contract: float
    lot: float
    closes_weekend: bool
    seed: int

    @property
    def point(self) -> float:
        return float(f"1e-{self.digits}")


MARKETS = (
    Market("XAUUSD", 2, 2650.0, 1.6, 18, 100.0, 0.03, True, 11),
    Market("EURUSD", 5, 1.08, 0.00035, 6, 100_000.0, 0.02, True, 23),
    Market("BTCUSD", 2, 64000.0, 70.0, 1200, 1.0, 0.01, False, 37),
)


class _Regime:
    """Tramo de mercado: dirección y fuerza, con impulsos cortos de mucho volumen."""

    def __init__(self, rng: random.Random):
        self._rng = rng
        self._left = 0
        self._burst = 0
        self._drift = 0.0
        self._burst_side = 1

    def next(self) -> tuple[float, float]:
        """(deriva, multiplicador de volumen) de la vela siguiente."""
        rng = self._rng
        if self._left == 0:
            self._left = 150 + int(rng.random() * 900)
            self._drift = (-0.16, -0.09, 0.0, 0.09, 0.16)[int(rng.random() * 5)]
        self._left -= 1
        if self._burst == 0 and rng.random() < 0.012:
            self._burst = 2 + int(rng.random() * 5)
            with_trend = rng.random() < 0.65
            side = 1 if self._drift > 0 or (self._drift == 0 and rng.random() < 0.5) else -1
            self._burst_side = side if with_trend else -side
        if self._burst:
            self._burst -= 1
            return self._burst_side * 1.6, 3.2
        return self._drift, 1.0


def _is_open(market: Market, time: int) -> bool:
    if not market.closes_weekend:
        return True
    weekday = (time // DAY + 3) % 7  # el 1 de enero de 1970 fue jueves
    return weekday < 5 and time % DAY >= H1


def make_candles(market: Market, step: int, start: int, days: int) -> list[Candle]:
    """Velas cerradas de `step` segundos, de la más antigua a la más reciente."""
    rng = random.Random(market.seed * 1000 + step)
    regime = _Regime(rng)
    scale = market.volatility if step == M5 else market.volatility * 0.45
    price = market.price
    candles = []
    for time in range(start, start + days * DAY, step):
        if not _is_open(market, time):
            continue
        drift, activity = regime.next()
        path = [price + scale * 0.1 * (rng.random() - 0.5)]
        for _ in range(_STEPS_PER_CANDLE):
            noise = rng.random() + rng.random() + rng.random() - 1.5
            path.append(path[-1] + scale * (drift / _STEPS_PER_CANDLE + 0.75 * noise))
        price = path[-1]
        expensive = time % DAY < 2 * H1 or rng.random() < 0.02
        candles.append(
            {
                "time": time,
                "open": round(path[0], market.digits),
                "high": round(max(path) + scale * 0.15 * rng.random(), market.digits),
                "low": round(min(path) - scale * 0.15 * rng.random(), market.digits),
                "close": round(price, market.digits),
                "volume": int(activity * (200 + 300 * rng.random()) * step / M5) + 1,
                "spread": int(market.spread * (6 if expensive else 1) * (0.8 + 0.6 * rng.random())),
            }
        )
    return candles


def resample(candles: list[Candle], step: int) -> list[Candle]:
    """Velas de una temporalidad mayor. El spread es el de la última vela fina."""
    groups: dict[int, list[Candle]] = {}
    for candle in candles:
        groups.setdefault(candle["time"] - candle["time"] % step, []).append(candle)
    return [
        {
            "time": time,
            "open": group[0]["open"],
            "high": max(c["high"] for c in group),
            "low": min(c["low"] for c in group),
            "close": group[-1]["close"],
            "volume": sum(c["volume"] for c in group),
            "spread": group[-1]["spread"],
        }
        for time, group in groups.items()
    ]


@cache
def history(market: Market) -> list[Candle]:
    """90 días de M5: el historial del que salen las demás temporalidades. No se debe modificar."""
    return make_candles(market, M5, MONDAY, 90)


@cache
def minutes() -> list[Candle]:
    """12 días de M1 del oro, para las señales de Telegram y las zonas de M1. No se debe modificar."""
    return make_candles(MARKETS[0], M1, DST_WEEK, 12)


def flat_candles(count: int) -> list[Candle]:
    """Precio inmóvil, sin volumen ni spread: ATR cero y RSI sin pérdidas."""
    return [
        {"time": MONDAY + i * M15, "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0} for i in range(count)
    ]
