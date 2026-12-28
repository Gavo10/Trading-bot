"""Lo que se lee de MetaTrader y lo que se le pide, sin depender de su librería. Las horas son las del servidor."""

from dataclasses import dataclass
from typing import Literal

from app.domain.models import AgentName, Side

# Aceptada en la página o abierta por un agente
BotOpener = Literal[
    "app", "telegram", "zones", "ict", "caja", "apertura935", "rsi_soporte", "ema_pullback", "ema_pivotes", "auto"
]
TradeActor = BotOpener | Literal["desktop", "mobile", "web", "program"]  # «program»: el programa de otro
CloseReason = TradeActor | Literal["tp", "sl", "stopout"]
PositionOrigin = Literal["desktop", "mobile", "web", "expert", "other"]
PositionOutcome = Literal["won", "lost", "closed"]
DailyGroup = Literal["all", "mobile", "telegram"]

DAILY_GROUPS: tuple[DailyGroup, ...] = ("all", "mobile", "telegram")


@dataclass(frozen=True, slots=True)
class SymbolSpec:
    """Ficha de un símbolo. `name`: cómo lo llama el broker (XAUUSD+); `contract_size`: unidades por lote;
    `stops_level`: distancia mínima del SL y del TP al precio, en puntos."""

    name: str
    digits: int
    point: float
    volume_min: float
    volume_max: float
    volume_step: float
    contract_size: float
    currency_profit: str
    stops_level: int


@dataclass(frozen=True, slots=True)
class TerminalStatus:
    """`responds`: el terminal contesta; `connected`: además está conectado al servidor del broker."""

    responds: bool
    connected: bool


@dataclass(frozen=True, slots=True)
class Quote:
    """Último tick. Su hora es la única forma de saber la del servidor."""

    bid: float
    ask: float
    time: int


@dataclass(frozen=True, slots=True)
class Account:
    balance: float
    equity: float
    currency: str
    demo: bool


@dataclass(frozen=True, slots=True)
class Fill:
    """Lo que quedó en el mercado al abrir una posición."""

    ticket: int
    entry: float
    sl: float
    tp: float
    volume: float
    time: int


@dataclass(frozen=True, slots=True)
class LostOpening:
    """Apertura enviada cuya respuesta se perdió: lo que hace falta para buscarla. `trade_id`: la señal que la pidió."""

    trade_id: str
    side: Side
    opener: BotOpener
    comment: str
    since: int
    agent: AgentName | None


@dataclass(frozen=True, slots=True)
class Position:
    """Posición abierta, la haya abierto quien sea. `sl` y `tp` son 0 si no tiene."""

    ticket: int
    side: Side
    volume: float
    entry: float
    sl: float
    tp: float
    profit: float
    time: int
    origin: PositionOrigin


@dataclass(frozen=True, slots=True)
class OpenStatus:
    """`profit` incluye lo ya cerrado en parciales."""

    sl: float
    tp: float
    profit: float
    volume: float


@dataclass(frozen=True, slots=True)
class ClosedStatus:
    outcome: PositionOutcome
    exit_price: float
    pnl: float
    time: int


PositionStatus = OpenStatus | ClosedStatus


@dataclass(frozen=True, slots=True, kw_only=True)
class AccountTrade:
    """Operación del historial de la cuenta, abierta o cerrada. `sl_open` y `tp_open`: los que tenía al entrar;
    `sl_tp_from`: si `sl` y `tp` son los del cierre, los de la apertura o los actuales; `magic`: el número con el que la
    abrió un programa."""

    position: int
    symbol: str
    side: Side
    volume: float
    open_time: int
    entry: float
    sl: float
    tp: float
    sl_open: float
    tp_open: float
    sl_tp_from: Literal["close", "open", "now"]
    close_time: int | None
    exit: float | None
    profit: float
    opened_by: TradeActor
    closed_by: CloseReason | None
    comment: str
    is_open: bool
    magic: int = 0


@dataclass(frozen=True, slots=True)
class DayResult:
    """Resultado de un día. `date`: AAAA-MM-DD; `trades`: cierres de ese día."""

    date: str
    profit: float
    trades: int


DailyResults = dict[DailyGroup, list[DayResult]]
