"""Decisiones sobre las señales del bot."""

from typing import Literal

from fastapi import APIRouter

from app.api.dependencies import BookDep, ServicesDep
from app.api.errors import ORDER_ERRORS
from app.api.schemas.trades import CloseAtAllResponse, CloseAtRequest, LevelsRequest, SignalsResponse
from app.api.views import signal_items
from app.services.signal_service import Decision, SignalService

router = APIRouter(tags=["señales"], responses=ORDER_ERRORS)


def _visible(book: SignalService) -> SignalsResponse:
    return SignalsResponse(signals=signal_items(book.visible()))


@router.put("/close-at-all")
async def close_all_at(body: CloseAtRequest, book: BookDep, services: ServicesDep) -> CloseAtAllResponse:
    """Botón TP1, TP2 o TP3 del símbolo: vale para las operaciones abiertas y para las que se abran. No afecta a las de
    Telegram."""
    failures = await services.agents.set_close_at_all(book.symbol, body.tp)
    return CloseAtAllResponse(
        close_at_all=services.agents.settings.close_at_all,
        errors=[f"#{ticket}: {failure.message}" for failure in failures for ticket in failure.tickets],
    )


@router.put("/signals/{signal_id}/close-at")
async def close_signal_at(
    signal_id: str, body: CloseAtRequest, book: BookDep, services: ServicesDep
) -> SignalsResponse:
    """TP en el que se cierra entera. Si el precio ya lo pasó, se cierra a mercado."""
    await services.orders.set_close_at(book, signal_id, body.tp)
    return _visible(book)


@router.put("/signals/{signal_id}/levels")
async def move_signal_levels(
    signal_id: str, body: LevelsRequest, book: BookDep, services: ServicesDep
) -> SignalsResponse:
    """SL o TP arrastrado en la gráfica. Un TP movido quita «Cerrar todo en» y es al que se vuelve al quitarlo."""
    await services.orders.move_levels(book, signal_id, body.sl, body.tp)
    return _visible(book)


@router.post("/signals/{signal_id}/{action}")
async def decide_signal(
    signal_id: str, action: Literal["accept", "close"] | Decision, book: BookDep, services: ServicesDep
) -> SignalsResponse:
    """`accept` abre la operación y `close` la cierra a mercado. `reject`, `decline` y `dismiss` quitan de la lista una
    señal pendiente, una que ya pasó y una operación terminada. Cortar la petición no cancela la orden."""
    if action == "accept":
        await services.orders.open_signal(book, signal_id)
    elif action == "close":
        await services.orders.close_signal(book, signal_id)
    else:
        book.decide(signal_id, action)
    return _visible(book)
