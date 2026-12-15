"""Tipos que comparten los módulos del dominio."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Side = Literal["long", "short"]
SetupKind = Literal["pullback", "rsi", "breakout", "ob", "fvg"]
ZoneKind = Literal["ob", "fvg"]

SIDES: tuple[Side, ...] = ("long", "short")
TIMEFRAME_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400}
DAY_SECONDS = 86400


def direction(side: Side) -> int:
    """+1 en una compra y -1 en una venta."""
    return 1 if side == "long" else -1


def hour_of(timestamp: int) -> int:
    """Hora del día (0-23) de una marca de tiempo."""
    return timestamp // 3600 % 24


@dataclass(frozen=True, slots=True)
class Bar:
    """Vela de MetaTrader: precios Bid, hora de apertura en el reloj del servidor, «tick volume» y spread en puntos."""

    time: int
    open: float
    high: float
    low: float
    close: float
    volume: int = 0
    spread: int = 0


@dataclass(frozen=True, slots=True)
class PriceSeries:
    """Las velas en columnas, con el spread en precio: simular un trade recorre miles y así es más rápido."""

    time: list[int]
    high: list[float]
    low: list[float]
    close: list[float]
    spread: list[float]

    @classmethod
    def from_bars(cls, bars: Sequence[Bar], point: float) -> "PriceSeries":
        return cls(
            time=[b.time for b in bars],
            high=[b.high for b in bars],
            low=[b.low for b in bars],
            close=[b.close for b in bars],
            spread=[b.spread * point for b in bars],
        )


@dataclass(frozen=True, slots=True)
class Zone:
    """Order Block o FVG. `start`: vela donde empieza; `known`: cuándo se supo (cierre de la vela que la completó);
    `end`: cierre de la vela que la invalidó, o None si sigue vigente."""

    id: str
    tf: str
    kind: ZoneKind
    side: Side
    bottom: float
    top: float
    start: int
    known: int
    end: int | None = None


@dataclass(frozen=True, slots=True)
class Setup:
    """Señal de una vela cerrada con sus niveles. `zone`: la zona que la dio, si es OB o FVG; `confirm`: el nombre de la
    vela de confirmación, si es Pullback, RSI o Ruptura."""

    setup: SetupKind
    side: Side
    entry: float
    sl: float
    tps: tuple[float, ...]
    zone: Zone | None = None
    confirm: str | None = None

    @property
    def tp(self) -> float:
        """El TP de la posición en MetaTrader: el último de la escalera."""
        return self.tps[-1]


@dataclass(frozen=True, slots=True)
class ChannelSignal:
    """Señal completa de un canal de Telegram. `utc`: hora del mensaje, en UTC."""

    utc: int
    side: Side
    sl: float
    tps: tuple[float, ...]
    zone: tuple[float, float] | None = None
    channel: str = ""
