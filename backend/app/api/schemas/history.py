"""Historial de la cuenta."""

from typing import Literal

from app.api.schemas.base import ApiModel
from app.domain.broker import CloseReason, TradeActor
from app.domain.models import OddsBasis


class HistoryItem(ApiModel):
    """Una operación. Las horas son las del servidor, salvo `open_utc` y `close_utc`. `detail` y `tps` solo vienen si el
    programa sabe con qué señal se abrió."""

    position: int
    symbol: str
    side: Literal["buy", "sell"]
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
    magic: int
    comment: str
    open: bool
    strategy: str | None
    strategy_name: str | None
    timeframe: str | None
    prob_open: float | None
    prob_basis: OddsBasis | None
    prob_live: float | None
    prob_target: int | None
    open_utc: int | None
    close_utc: int | None
    detail: str | None = None
    tps: list[float] | None = None


class HistoryResponse(ApiModel):
    """`digits` y `symbols` (nombre en la configuración), por el nombre en el broker; `now`: hora del servidor."""

    rows: list[HistoryItem]
    currency: str
    digits: dict[str, int]
    symbols: dict[str, str]
    now: int
