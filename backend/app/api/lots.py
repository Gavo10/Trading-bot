"""Lotaje de cada símbolo."""

from fastapi import APIRouter

from app.api.dependencies import BookDep
from app.api.errors import error_responses
from app.api.schemas.trades import LotRequest, LotResponse
from app.api.views import lot_of

router = APIRouter(prefix="/lot", tags=["lotaje"])


@router.get("", responses=error_responses(404))
async def read_lot(book: BookDep) -> LotResponse:
    return lot_of(book)


@router.put("", responses=error_responses(404))
async def change_lot(body: LotRequest, book: BookDep) -> LotResponse:
    """El de las órdenes nuevas, ajustado al paso del broker. 422, con el motivo en `detail`, si no lo admite."""
    book.set_lot(body.lot)
    return lot_of(book)
