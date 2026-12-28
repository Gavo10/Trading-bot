"""Cierres de posiciones, también de las que no abrió el programa."""

from fastapi import APIRouter

from app.api.dependencies import BookDep, ServicesDep
from app.api.errors import ORDER_ERRORS
from app.api.schemas.trades import (
    CloseFailure,
    CloseTradesRequest,
    CloseTradesResponse,
    LevelsRequest,
    ManualOrderRequest,
    ManualOrderResponse,
    PositionItem,
    PositionsResponse,
)
from app.api.telegram import current_telegram
from app.api.views import position_items, signal_items
from app.assembly import Services
from app.services.signal_service import SignalService

router = APIRouter(tags=["posiciones"], responses=ORDER_ERRORS)


async def _external(services: Services, book: SignalService) -> list[PositionItem]:
    await services.monitor.refresh_external(book, force=True)
    return position_items(services.monitor.external.get(book.symbol, ()))


@router.post("/positions/open")
async def open_position(body: ManualOrderRequest, book: BookDep, services: ServicesDep) -> ManualOrderResponse:
    """Abre a mercado una operación del símbolo pedida a mano, con su SL y su TP."""
    fill = await services.orders.open_manual(book.spec, body.side, body.lot, body.sl, body.tp)
    return ManualOrderResponse(ticket=fill.ticket, positions=await _external(services, book))


@router.post("/positions/{ticket}/close")
async def close_position(ticket: int, book: BookDep, services: ServicesDep) -> PositionsResponse:
    """Cierra a mercado una posición del símbolo abierta fuera del programa. Si ya no está, no hace nada."""
    await services.orders.close_position(book.spec, ticket)
    return PositionsResponse(positions=await _external(services, book))


@router.put("/positions/{ticket}/levels")
async def move_position_levels(
    ticket: int, body: LevelsRequest, book: BookDep, services: ServicesDep
) -> PositionsResponse:
    """SL o TP arrastrado en la gráfica de una posición del símbolo abierta fuera del programa."""
    await services.orders.move_position_levels(book.spec, ticket, body.sl, body.tp)
    return PositionsResponse(positions=await _external(services, book))


@router.post("/close-trades")
async def close_trades(body: CloseTradesRequest, book: BookDep, services: ServicesDep) -> CloseTradesResponse:
    """Cierra las posiciones del símbolo, las abriera quien las abriera: todas, las que van ganando o el resto."""
    result = await services.orders.close_group(book.spec, body.which)
    positions = await _external(services, book)
    return CloseTradesResponse(
        closed=result.closed,
        pnl=result.pnl,
        gone=result.gone,
        errors=[CloseFailure.model_validate(failure) for failure in result.failures],
        signals=signal_items(book.visible()),
        positions=positions,
        telegram=current_telegram(services),
    )
