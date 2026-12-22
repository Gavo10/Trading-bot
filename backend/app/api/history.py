"""Historial de la cuenta."""

from fastapi import APIRouter

from app.api.dependencies import ServicesDep
from app.api.errors import error_responses
from app.api.schemas.history import HistoryResponse
from app.api.views import history_item

router = APIRouter(prefix="/history", tags=["cuenta"])


@router.get("", responses=error_responses(503), response_model_exclude_unset=True)
async def read_history(services: ServicesDep) -> HistoryResponse:
    """Todas las operaciones de la cuenta, con la estrategia o el canal que las abrió."""
    history = await services.history.read()
    return HistoryResponse(
        rows=[history_item(row) for row in history.rows],
        currency=history.currency,
        digits=dict(history.digits),
        symbols=dict(history.symbols),
        now=history.now,
    )
