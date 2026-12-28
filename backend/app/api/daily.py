"""Resultado por día."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import ServicesDep
from app.api.errors import error_responses
from app.api.schemas.daily import DailyResponse
from app.api.views import daily_view
from app.repositories.broker.errors import BrokerConnectionError

router = APIRouter(prefix="/daily", tags=["cuenta"])


@router.get("/month", responses=error_responses(503))
async def month_daily(
    services: ServicesDep,
    year: Annotated[int, Query(ge=2000, le=2100)],
    month: Annotated[int, Query(ge=1, le=12)],
) -> DailyResponse:
    """El resultado de cada día de un mes, para el calendario y la gráfica de líneas."""
    report = await services.daily.month(year, month)
    if report is None:
        raise BrokerConnectionError("MetaTrader no responde: no se pudo leer el historial.")
    return daily_view(report)


@router.post("/refresh", responses=error_responses(503))
async def refresh_daily(services: ServicesDep) -> DailyResponse:
    """Vuelve a leer el historial de MetaTrader al momento."""
    report = await services.daily.refresh()
    if report is None:
        raise BrokerConnectionError("Aún no hay datos de MetaTrader.")
    return daily_view(report)
