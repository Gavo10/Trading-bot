"""Señales, operaciones de Telegram, posiciones de fuera y lo que se puede pedir sobre ellas."""

from app.api.schemas.base import ApiModel
from app.domain.broker import PositionOrigin
from app.domain.models import Side, SignalOutcome, SignalStatus, TelegramStatus, ZoneKind
from app.domain.results import Profile
from app.services.order_service import CloseGroup


class LotRequest(ApiModel):
    lot: float


class LotResponse(ApiModel):
    """Lotaje de un símbolo y los que admite el broker."""

    symbol: str
    lot: float
    min: float
    max: float
    step: float


class SignalZone(ApiModel):
    tf: str
    kind: ZoneKind
    start: int
    bottom: float
    top: float


class SignalItem(ApiModel):
    """Señal del bot. `stage`: TP tocados; `close_at`: TP en el que se cierra entera (null: el último); `in_doubt`: se
    envió su orden y no se sabe si entró: no se puede aceptar ni rechazar, y `note` lo explica."""

    id: str
    timeframe: str
    setup: str
    setup_name: str
    side: Side
    bar_time: int
    entry: float
    sl: float
    tp: float
    probability: float | None
    samples: int | None
    status: SignalStatus
    outcome: SignalOutcome | None
    outcome_time: int | None
    lot: float | None
    pnl: float | None
    ticket: int | None
    open_time: int | None
    live_pnl: float | None
    zone: SignalZone | None
    agent: str | None
    note: str | None
    symbol: str
    tp1: float | None
    stage: int
    tps: list[float] | None
    close_at: int | None
    prob_open: float | None
    prob_live: float | None
    prob_target: int | None
    confirm: str | None
    in_doubt: bool


class TelegramItem(ApiModel):
    """Señal de un canal y su operación. `reason`: por qué no se operó; `cur_sl` y `cur_tp`: los de ahora; `fixes`:
    correcciones hechas al leer el mensaje."""

    id: str
    channel: str
    posted: float
    status: TelegramStatus
    side: Side
    zone: tuple[float, float] | None
    sl: float | None
    tps: list[float]
    setup_no: int | None
    reason: str | None
    ticket: int | None
    entry: float | None
    lot: float | None
    open_time: int | None
    stage: int
    cur_sl: float | None
    cur_tp: float | None
    live_pnl: float | None
    note: str | None
    fixes: str | None
    close_at: int | None
    prob_open: float | None
    prob_live: float | None
    prob_target: int | None


class TelegramAgent(ApiModel):
    status: str
    message: str
    channels: list[str]
    enabled: bool


class TelegramView(ApiModel):
    """`profile`: en qué parecen basarse los canales."""

    agent: TelegramAgent
    items: list[TelegramItem]
    profile: Profile | None


class PositionItem(ApiModel):
    """Posición que no abrió el programa. `sl` y `tp` son 0 si no tiene."""

    ticket: int
    side: Side
    volume: float
    entry: float
    sl: float
    tp: float
    profit: float
    time: int
    origin: PositionOrigin
    prob_live: float | None


class SignalsResponse(ApiModel):
    signals: list[SignalItem]


class TelegramResponse(ApiModel):
    telegram: TelegramView


class PositionsResponse(ApiModel):
    positions: list[PositionItem]


class CloseAtRequest(ApiModel):
    """1, 2 o 3; null: el último TP."""

    tp: int | None = None


class LevelsRequest(ApiModel):
    """Precios nuevos del SL y del TP de una posición; null: el que tenga."""

    sl: float | None = None
    tp: float | None = None


class ManualOrderRequest(ApiModel):
    """Operación abierta a mano en la página: compra o venta, lotaje, SL y TP en precio. Sin SL ni TP: a 40 pips y
    1:1,5; con uno solo, el otro guarda esa proporción."""

    side: Side
    lot: float
    sl: float | None = None
    tp: float | None = None


class ManualOrderResponse(PositionsResponse):
    """`ticket`: el de la posición nueva, que sale entre las abiertas fuera del bot."""

    ticket: int


class CloseAtAllResponse(ApiModel):
    """`close_at_all`: TP elegido por símbolo; `errors`: las operaciones que no se pudieron cambiar."""

    close_at_all: dict[str, int]
    errors: list[str]


class CloseTradesRequest(ApiModel):
    which: CloseGroup


class CloseFailure(ApiModel):
    tickets: list[int]
    message: str


class CloseTradesResponse(ApiModel):
    """`gone`: las que tocaron su SL o su TP justo antes."""

    closed: int
    pnl: float
    gone: int
    errors: list[CloseFailure]
    signals: list[SignalItem]
    positions: list[PositionItem]
    telegram: TelegramView
