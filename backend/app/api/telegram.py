"""Operaciones del agente de Telegram."""

from fastapi import APIRouter

from app.api.dependencies import ServicesDep
from app.api.errors import ORDER_ERRORS
from app.api.schemas.trades import CloseAtRequest, TelegramResponse, TelegramView
from app.api.views import telegram_view
from app.assembly import Services

router = APIRouter(prefix="/telegram", tags=["telegram"], responses=ORDER_ERRORS)


def current_telegram(services: Services) -> TelegramView:
    return telegram_view(services.page.telegram(), services.agents.settings.enabled["telegram"])


@router.put("/{trade_id}/close-at")
async def close_telegram_at(trade_id: str, body: CloseAtRequest, services: ServicesDep) -> TelegramResponse:
    """TP en el que se cierra entera. Si el precio ya lo pasó, se cierra a mercado."""
    await services.orders.set_close_at(services.telegram_book, trade_id, body.tp)
    return TelegramResponse(telegram=current_telegram(services))


@router.post("/{trade_id}/close")
async def close_telegram(trade_id: str, services: ServicesDep) -> TelegramResponse:
    await services.orders.close_signal(services.telegram_book, trade_id)
    return TelegramResponse(telegram=current_telegram(services))
