"""Diccionarios que entran o salen del dominio: sus claves son las que espera la página o las de los archivos guardados.

Los conceptos con los que operan las reglas están en `models`.
"""

from collections.abc import Sequence
from typing import Literal, NotRequired, TypedDict

from app.domain.models import SetupKind, Side, ZoneKind

# ---------- Salidas ----------


class ExitParameters(TypedDict):
    sl_atr: float
    tp_atr: list[float]
    tp_count: int
    trail_atr: float
    trail_from: int


# ---------- Zonas ----------


class PublicZone(TypedDict):
    """Zona tal como se envía a la gráfica."""

    id: str
    tf: str
    kind: ZoneKind
    side: Side
    bottom: float
    top: float
    start: int
    end: int | None


# ---------- Soportes, resistencias y Fibonacci ----------


class SupportResistance(TypedDict):
    """`last`: hora del último swing del nivel."""

    role: Literal["support", "resistance"]
    price: float
    touches: int
    last: int


class FibonacciLevel(TypedDict):
    kind: Literal["edge", "retracement", "extension"]
    ratio: float
    price: float


class TimedPrice(TypedDict):
    time: int
    price: float


class Fibonacci(TypedDict):
    """`b_confirmed`: si B ya es un giro o aún es el extremo del tramo que se forma; `levels`: de A a la extensión
    mayor; `now`: dónde está el último cierre, 0 en B y 1 en A (más de 1 si rompió A, menos de 0 si superó B)."""

    dir: int
    a: TimedPrice
    b: TimedPrice
    b_confirmed: bool
    atr: float | None
    levels: list[FibonacciLevel]
    now: float


class ChartLevels(TypedDict):
    sr: list[SupportResistance]
    fib: Fibonacci | None


class LevelParameters(TypedDict):
    pivot: int
    sr_bars: int
    sr_tolerance: float
    sr_min_touches: int
    sr_per_side: int
    zigzag_atr: float
    retracements: list[float]
    extensions: list[float]
    study_levels: list[float]
    control_levels: list[float]
    targets: list[float]
    max_bars: dict[str, int]


class StudyTarget(TypedDict):
    """`hit`: parte de las operaciones que ganan; `avg_r`: resultado medio en R; `break_even`: aciertos que hacen falta
    para no perder, sin costes."""

    ratio: float
    hit: float | None
    avg_r: float | None
    break_even: float


class StudyRow(TypedDict):
    """Un nivel de entrada. `fib`: si es de Fibonacci o de control."""

    ratio: float
    fib: bool
    trades: int
    targets: list[StudyTarget]


# Sintaxis de función porque "from" es una palabra reservada.
Study = TypedDict(
    "Study",
    {"tf": str, "bars": int, "from": int | None, "to": int | None, "impulses": int, "rows": list[StudyRow]},
)


# ---------- Qué esperan los agentes ----------


class WatchItem(TypedDict):
    """Lo que espera un lado de una estrategia. `wait`: si ahora puede salir; `level`: el precio que vigila; `text`: qué
    falta, o por qué no espera nada; `short`: lo mismo en pocas palabras."""

    agent: str
    setup: SetupKind
    name: str
    tf: str
    side: Side
    wait: bool
    level: float | None
    text: str
    short: str


class Trend(TypedDict):
    """`dir`: +1 alcista, -1 bajista, 0 sin tendencia; `bars`: velas que lleva así; `fast`, `slow` y `slow_before`: la
    EMA20, la EMA50 y la EMA50 de TREND_SLOPE_BARS velas antes."""

    dir: int
    bars: int
    fast: float
    slow: float
    slow_before: float
    text: str


# ---------- Backtest ----------


Verdict = Literal["rentable", "sin confirmar", "no rentable"]


class Evidence(TypedDict):
    """Lo que decide el veredicto. `p_profit`: parte de los remuestreos que ganan; `halves`: resultado de cada mitad del
    historial; `p_random`: parte de las estrategias al azar que igualan o superan el resultado."""

    trades: int
    total: float
    halves: list[float]
    p_profit: float | None
    p_random: float | None


class MonteCarlo(Evidence):
    """`p5`, `p50` y `p95`: percentiles del resultado; `dd95`: la caída que solo se supera en 1 de cada 20
    remuestreos."""

    avg: float | None
    win: float | None
    p5: float | None
    p50: float | None
    p95: float | None
    dd95: float | None
    verdict: Verdict


class StrategyResult(MonteCarlo):
    """`tp1`: parte de los trades que llegaron a TP1."""

    setup: str
    tf: str
    name: str
    days: int
    tp1: float | None


# ---------- Perfil de Telegram ----------


class StoredMessage(TypedDict, total=False):
    """Mensaje del historial de los canales, con las claves del archivo en el que se guardan. `fecha`: ISO 8601."""

    canal: str | None
    id: int
    fecha: str
    texto: str | None


class ReceivedSignal(TypedDict, total=False):
    """Lo que se usa de una señal recibida por el agente de Telegram. `posted`: hora del mensaje, en UTC."""

    posted: float | None
    side: Side
    zone: Sequence[float] | None
    sl: float | None
    tps: Sequence[float] | None
    channel: str | None


class TraitShare(TypedDict):
    """Parte de las señales y de los momentos al azar que tienen el rasgo. `z`: prueba z de dos proporciones."""

    key: str
    name: str
    telegram: float
    random: float
    z: float


class StyleTrait(TypedDict):
    """Rasgo que distingue al canal. `more`: aparece más que al azar."""

    key: str
    name: str
    more: bool
    telegram: float
    random: float


# Sintaxis de función porque "from" es una palabra reservada.
Profile = TypedDict(
    "Profile",
    {
        "signals": int,
        "matched": int,
        "traits": list[TraitShare],
        "style": list[StyleTrait],
        "tp1_rate": float | None,
        "tp1_known": NotRequired[int],
        "random_tp1_rate": float | None,
        "from": int | None,
        "to": int | None,
    },
)
