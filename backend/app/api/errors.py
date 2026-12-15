"""Traduce los errores de los servicios y del broker a respuestas, siempre `{"detail": mensaje para el usuario}`."""

import logging
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError, OrderRejectedError
from app.services.errors import InvalidLotError, InvalidRequestError, NotAllowedError, NotFoundError

log = logging.getLogger(__name__)

STATUS_CODES: dict[type[Exception], int] = {
    NotFoundError: 404,
    InvalidRequestError: 400,
    InvalidLotError: 422,
    NotAllowedError: 409,
    OrderRejectedError: 409,
    BrokerConnectionError: 503,  # no se envió nada: se puede repetir
    OrderOutcomeUnknownError: 504,  # puede que entrara: no se debe repetir sin comprobarlo
}

UNEXPECTED = (
    "Error inesperado. Si estabas enviando una orden, comprueba en MetaTrader si entró antes de repetirla. "
    "El detalle está en la ventana del programa."
)


class ErrorResponse(BaseModel):
    detail: str


def error_responses(*codes: int) -> dict[int | str, dict[str, object]]:
    """Para que OpenAPI describa los errores de una ruta."""
    return {code: {"model": ErrorResponse} for code in (403, *codes)}


ORDER_ERRORS = error_responses(404, 409, 503, 504)


def add_error_handlers(app: FastAPI) -> None:
    for error, status in STATUS_CODES.items():
        app.add_exception_handler(error, _handler(status))
    app.add_exception_handler(Exception, _unexpected)


def _handler(status: int) -> Callable[[Request, Exception], JSONResponse]:
    def handle(request: Request, error: Exception) -> JSONResponse:
        log.info("%s %s: %d %s", request.method, request.url.path, status, error)
        return JSONResponse({"detail": str(error)}, status_code=status)

    return handle


def _unexpected(_: Request, __: Exception) -> JSONResponse:
    """Uvicorn registra además la traza."""
    return JSONResponse({"detail": UNEXPECTED}, status_code=500)
