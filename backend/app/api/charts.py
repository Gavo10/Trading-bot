"""Velas que se piden sueltas."""

from fastapi import APIRouter

from app.api.dependencies import BookDep, ServicesDep
from app.api.errors import error_responses
from app.api.schemas.charts import FibonacciResponse, OlderBarsResponse, TradeBarsResponse
from app.api.views import candles
from app.domain import levels
from app.services.chart_service import MAX_OLDER_BARS

router = APIRouter(tags=["velas"])


@router.get("/bars", responses=error_responses(400, 404, 503), response_model_exclude_unset=True)
async def read_older_bars(
    timeframe: str, before: int, book: BookDep, services: ServicesDep, count: int = MAX_OLDER_BARS
) -> OlderBarsResponse:
    """Las velas anteriores a `before` (hora del servidor)."""
    older = await services.charts.older_bars(book.spec.name, timeframe, before, count)
    response = OlderBarsResponse(symbol=book.symbol, timeframe=timeframe, bars=candles(older.bars), end=not older.bars)
    if response.end:
        response.max_bars = older.max_bars
    return response


@router.get("/trade-bars", responses=error_responses(400, 503))
async def read_trade_bars(
    symbol: str, start: int, services: ServicesDep, end: int | None = None, timeframe: str | None = None
) -> TradeBarsResponse:
    """Velas de una operación del historial, en hora del servidor. `symbol`: su nombre en el broker. Sin `end`, sigue
    abierta; sin `timeframe`, se elige según lo que duró."""
    chart = await services.charts.trade_bars(symbol, start, end, timeframe)
    return TradeBarsResponse(
        symbol=symbol,
        timeframe=chart.timeframe,
        requested=timeframe,
        wanted=chart.wanted,
        bars=candles(chart.bars),
        partial=chart.partial,
        now=chart.now,
    )


@router.get("/fibonacci", responses=error_responses(400, 503))
async def read_fibonacci(services: ServicesDep, timeframe: str = "M15") -> FibonacciResponse:
    """El impulso actual del símbolo principal, sus velas y el estudio del historial, que tarda en calcularse."""
    chart = await services.charts.fibonacci(timeframe)
    book, study = next(iter(services.books.values())), services.backtests.study
    return FibonacciResponse(
        symbol=book.symbol,
        name=book.spec.name,
        digits=book.spec.digits,
        timeframe=timeframe,
        fib=chart.fib,
        bars=candles(chart.bars),
        params=levels.describe(),
        study=study.timeframes.get(timeframe) if study else None,
        study_at=study.computed_at if study else None,
    )
