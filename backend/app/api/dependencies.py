"""Lo que reciben las rutas. Los servicios los deja en `app.state` el arranque (`main.create_app`).

Son `async` para que FastAPI no las ejecute en otro hilo: los servicios solo se usan desde el bucle principal.
"""

from typing import Annotated

from fastapi import Depends
from fastapi.requests import HTTPConnection

from app.assembly import Services
from app.core.config import Settings
from app.services.errors import NotFoundError
from app.services.signal_service import SignalService


async def get_settings(connection: HTTPConnection) -> Settings:
    settings: Settings = connection.app.state.settings
    return settings


async def get_services(connection: HTTPConnection) -> Services:
    services: Services = connection.app.state.services
    return services


SettingsDep = Annotated[Settings, Depends(get_settings)]
ServicesDep = Annotated[Services, Depends(get_services)]


async def get_book(services: ServicesDep, symbol: str | None = None) -> SignalService:
    """Las señales de `symbol`; sin él, las del principal."""
    key = symbol.upper() if symbol else next(iter(services.books))
    if key not in services.books:
        raise NotFoundError(f"Símbolo desconocido: {symbol}")
    return services.books[key]


BookDep = Annotated[SignalService, Depends(get_book)]
