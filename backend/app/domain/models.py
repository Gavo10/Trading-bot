"""Tipos que comparten los módulos del dominio."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Side = Literal["long", "short"]
SetupKind = Literal[
    "pullback",
    "rsi",
    "breakout",
    "ob",
    "fvg",
    "ict",
    "caja",
    "apertura935",
    "rsi_soporte",
    "ema_pullback",
    "ema_pivotes",
]
ZoneKind = Literal["ob", "fvg"]

SIDES: tuple[Side, ...] = ("long", "short")
TIMEFRAME_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400}
DAY_SECONDS = 86400
CHART_TIMEFRAMES = ("M1", "M15", "M30", "H1", "H4")  # las que se pueden ver en la gráfica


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
class ChannelMessage:
    """Mensaje nuevo o editado de un canal de Telegram. `posted`: hora de publicación, en UTC."""

    chat_id: int
    channel: str
    msg_id: int
    text: str
    posted: float


@dataclass(frozen=True, slots=True)
class ChannelSignal:
    """Señal completa de un canal de Telegram. `utc`: hora del mensaje, en UTC."""

    utc: int
    side: Side
    sl: float
    tps: tuple[float, ...]
    zone: tuple[float, float] | None = None
    channel: str = ""


# ---------- Lo que se guarda ----------

SignalStatus = Literal["pending", "missed", "accepted", "rejected", "declined", "archived", "dropped"]
SignalOutcome = Literal["won", "lost", "no_result", "closed"]
TelegramStatus = Literal["waiting", "executing", "open", "closed", "skipped", "expired"]
TelegramOutcome = Literal["won", "lost", "closed"]
AgentName = Literal[
    "patterns", "telegram", "zones", "ict", "caja", "apertura935", "rsi_soporte", "ema_pullback", "ema_pivotes", "auto"
]
OddsBasis = Literal["estrategia", "telegram", "distancias"]

VISIBLE_SIGNALS: tuple[SignalStatus, ...] = ("pending", "missed", "accepted")
VISIBLE_TRADES: tuple[TelegramStatus, ...] = ("waiting", "executing", "open", "skipped")
YOUTUBE_AGENTS: tuple[AgentName, ...] = (
    "caja",
    "apertura935",
    "rsi_soporte",
    "ema_pullback",
    "ema_pivotes",
)  # los de app.domain.youtube
AGENT_NAMES: tuple[AgentName, ...] = ("patterns", "telegram", "zones", "ict", *YOUTUBE_AGENTS, "auto")
AGENTS_ON_BY_DEFAULT: tuple[AgentName, ...] = ("patterns",)  # decide qué señales salen; no abre operaciones


@dataclass(frozen=True, slots=True)
class SignalZone:
    """Zona que dio la entrada de una señal de OB o FVG."""

    tf: str
    kind: ZoneKind
    start: int
    bottom: float
    top: float


@dataclass(frozen=True, slots=True)
class PlannedLevels:
    """Niveles de la señal antes de ejecutarse. Después, los de la señal son los de la posición."""

    entry: float
    sl: float
    tp: float


@dataclass(frozen=True, slots=True)
class OpenAttempt:
    """Apertura enviada cuya respuesta falta. `since`: hora del servidor leída antes de enviarla; `sent`: la del
    equipo; `agent`: el que la envió, o None si la aceptó el usuario."""

    since: int
    sent: float
    agent: AgentName | None


@dataclass(frozen=True, slots=True)
class PartialClose:
    """Cierre parcial enviado cuya respuesta falta: `volume` de los `held` lotes que tenía la posición, al tocar el TP
    número `tp`. `sent`: hora del equipo."""

    tp: int
    volume: float
    held: float
    sent: float


@dataclass(slots=True, kw_only=True)
class Signal:
    """Señal del bot, con lo que decidió el usuario (`status`) y cómo terminó (`outcome`, None si no ha terminado).

    Las horas son las del servidor, salvo `created`, que es la del equipo."""

    id: str
    symbol: str
    timeframe: str
    setup: str  # un SetupKind, o una estrategia retirada («scalp», «nyopen»...) en las señales antiguas
    setup_name: str
    side: Side
    bar_time: int
    entry: float
    sl: float
    tp: float
    tps: tuple[float, ...] | None = None  # None en las señales anteriores a la escalera
    tp1: float | None = None
    stage: int = 0  # TP tocados
    close_at: int | None = None  # TP en el que se cierra todo; None: el último
    confirm: str | None = None
    zone: SignalZone | None = None
    initial: bool = False  # vista al arrancar: los agentes no la abren
    agent: str | None = None  # el que la abrió
    agent_tried: tuple[str, ...] = ()  # los que ya intentaron abrirla
    note: str | None = None
    probability: float | None = None
    samples: int | None = None
    status: SignalStatus = "pending"
    lot: float | None = None
    outcome: SignalOutcome | None = None
    outcome_time: int | None = None
    exit_price: float | None = None
    pnl: float | None = None
    logged: bool = False  # terminada y valorada; el nombre es el del original
    ticket: int | None = None
    open_time: int | None = None
    live_pnl: float | None = None
    created: float | None = None
    # Desde que se ejecuta
    planned: PlannedLevels | None = None
    parts: tuple[float, ...] | None = None  # lotes que se cierran en cada TP
    prob_edge: float | None = None
    prob_open: float | None = None
    prob_target: int | None = None
    prob_live: float | None = None
    final_tp: float | None = None  # TP al que vuelve al quitar `close_at`: el que tenía antes, quizá movido a mano
    close_at_auto: bool = False  # `close_at` lo puso el botón del símbolo, no el usuario en la tarjeta
    closing: bool = False  # cierre enviado, pero aún no está en el historial de MetaTrader
    # Órdenes a medias. Se guardan antes de enviar nada, para que un reinicio no las pierda
    opening: OpenAttempt | None = None
    partial: PartialClose | None = None
    stop_pending: bool = False  # el SL aún no está donde manda `stage`


@dataclass(slots=True, kw_only=True)
class TelegramTrade:
    """Señal recibida por Telegram y la operación que se abrió con ella. `id`: «<chat>:<mensaje>».

    Las horas son las del equipo, salvo `open_time`, que es la del servidor."""

    id: str
    chat_id: int
    channel: str
    msg_id: int
    posted: float
    created: float
    status: TelegramStatus = "waiting"
    side: Side
    zone: tuple[float, float] | None = None
    sl: float | None = None
    tps: tuple[float, ...] = ()
    setup_no: int | None = None
    reason: str | None = None  # por qué no se operó
    ticket: int | None = None
    entry: float | None = None
    lot: float | None = None
    open_time: int | None = None
    stage: int = 0
    cur_sl: float | None = None
    cur_tp: float | None = None
    live_pnl: float | None = None
    note: str | None = None
    outcome: TelegramOutcome | None = None
    exit_price: float | None = None
    pnl: float | None = None
    decided: float | None = None
    closed_at: float | None = None
    logged: bool = False  # lo guardaba el original: ya no se usa
    text: str | None = None
    fixes: str | None = None  # correcciones hechas al leer el mensaje
    prob_edge: float | None = None
    prob_open: float | None = None
    prob_target: int | None = None
    prob_live: float | None = None
    close_at: int | None = None
    final_tp: float | None = None  # TP al que vuelve al quitar `close_at`: el que tenía antes, quizá movido a mano
    close_at_auto: bool = False  # `close_at` lo puso el botón del símbolo, no el usuario en la tarjeta
    closing: bool = False
    hidden: bool = False  # omitida que ya no se muestra
    opening: OpenAttempt | None = None  # se guarda antes de enviar la orden, como en `Signal`


@dataclass(frozen=True, slots=True)
class TradeOdds:
    """Probabilidad de éxito al abrir un ticket y de dónde salió."""

    open: float
    basis: OddsBasis
    time: int


@dataclass(frozen=True, slots=True)
class AgentSettings:
    """Casillas de los agentes y TP en el que se cierra todo, por símbolo (sin el símbolo: apagado)."""

    enabled: dict[AgentName, bool]
    close_at_all: dict[str, int]
