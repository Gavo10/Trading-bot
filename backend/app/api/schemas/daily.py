"""Resultado por día."""

from app.api.schemas.base import ApiModel


class Day(ApiModel):
    """`date`: AAAA-MM-DD."""

    date: str
    profit: float
    trades: int


class OperatedDay(Day):
    won: int
    lost: int
    no_result: int


class DailyGroup(ApiModel):
    days: list[Day]
    currency: str


class OperatedGroup(ApiModel):
    days: list[OperatedDay]
    currency: str


class ExcelStatus(ApiModel):
    ok: bool
    message: str


class DailyResponse(ApiModel):
    """De la cuenta: todo, lo abierto desde el celular y lo del agente de Telegram. `operated`: señales operadas."""

    all: DailyGroup
    mobile: DailyGroup
    telegram: DailyGroup
    operated: OperatedGroup
    excel: ExcelStatus
