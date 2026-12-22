"""Resultado por día."""

from fastapi import APIRouter

from app.api.dependencies import ServicesDep
from app.api.errors import error_responses
from app.api.schemas.daily import DailyResponse
from app.api.views import daily_view
from app.repositories.broker.errors import BrokerConnectionError

router = APIRouter(prefix="/daily", tags=["cuenta"])


@router.post("/refresh", responses=error_responses(503))
async def refresh_daily(services: ServicesDep) -> DailyResponse:
    """Vuelve a leer el historial de MetaTrader al momento."""
    report = await services.daily.refresh()
    if report is None:
        raise BrokerConnectionError("Aún no hay datos de MetaTrader.")
    return daily_view(report)
