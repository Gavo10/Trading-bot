"""Velas y lo que se dibuja con ellas."""

from app.api.schemas.base import ApiModel
from app.domain.results import Fibonacci, LevelParameters, Study


class Candle(ApiModel):
    time: int
    open: float
    high: float
    low: float
    close: float


class OlderBarsResponse(ApiModel):
    """`end`: no hay más. Entonces viene `max_bars`, las que deja leer el terminal."""

    symbol: str
    timeframe: str
    bars: list[Candle]
    end: bool
    max_bars: int | None = None


class TradeBarsResponse(ApiModel):
    """`requested`: la temporalidad pedida; `wanted`: la que tocaba; `timeframe`: la que tiene velas. `partial`: no
    llegan hasta la apertura."""

    symbol: str
    timeframe: str | None
    requested: str | None
    wanted: str
    bars: list[Candle]
    partial: bool
    now: int


class FibonacciResponse(ApiModel):
    """`fib`: el impulso actual; `study`: cómo habría ido entrar en cada nivel, y `study_at`, cuándo se calculó."""

    symbol: str
    name: str
    digits: int
    timeframe: str
    fib: Fibonacci | None
    bars: list[Candle]
    params: LevelParameters
    study: Study | None
    study_at: int | None
