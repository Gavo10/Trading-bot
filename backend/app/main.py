"""Arranque de la aplicación: `python -m app.main`."""

import logging
import socket
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app.api import agents, charts, daily, health, history, lots, page, positions, signals, stream, telegram
from app.api.errors import add_error_handlers
from app.assembly import Services, run_services
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.security import OwnPageOnly, is_local, own_hosts
from app.repositories.broker.errors import BrokerConnectionError

log = logging.getLogger(__name__)

CLOSING_SECONDS = 3  # lo que se espera a las páginas abiertas al cerrar; a las órdenes en curso se las espera siempre

type Starter = Callable[[Settings], AbstractAsyncContextManager[Services]]


def create_app(settings: Settings, start: Starter = run_services) -> FastAPI:
    """`start`: pone en marcha los servicios mientras la aplicación esté abierta."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        try:
            async with start(settings) as services:
                app.state.services = services
                log.info("Página lista: abre %s (Ctrl+C para salir)", page_url(settings))
                yield
        except BrokerConnectionError as error:
            log.error("%s", error)
            log.error("Abre MetaTrader 5 con tu cuenta iniciada (o completa backend/.env) y vuelve a intentarlo.")
            logging.getLogger("uvicorn.error").setLevel(logging.CRITICAL)  # ya está explicado: sin la traza
            raise

    # Sin /docs ni /redoc, que cargan programas de otra web. El contrato está en /openapi.json.
    app = FastAPI(title="Tradebot con MetaTrader", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.add_middleware(OwnPageOnly, hosts=own_hosts(settings))
    add_error_handlers(app)
    for module in (health, lots, daily, signals, telegram, positions, agents, history, charts):
        app.include_router(module.router, prefix="/api")
    app.include_router(stream.router)
    app.mount("/", page.Page())  # la última: recoge lo que no es de ninguna ruta
    return app


def page_url(settings: Settings) -> str:
    return f"http://{'127.0.0.1' if settings.host in ('0.0.0.0', '::') else settings.host}:{settings.port}"


def reserve_port(settings: Settings) -> socket.socket:
    """Antes de conectar con MetaTrader: dos programas abiertos a la vez operarían las mismas señales. OSError si está
    ocupado."""
    family = socket.AF_INET6 if ":" in settings.host else socket.AF_INET
    return socket.create_server((settings.host, settings.port), family=family)


def serve(settings: Settings, start: Starter = run_services) -> None:
    """Atiende la página hasta que se pulse Ctrl+C. SystemExit si no se puede arrancar."""
    try:
        listener = reserve_port(settings)
    except OSError as error:
        log.error("No se puede usar %s (%s). ¿Está ya abierto el programa?", page_url(settings), error)
        sys.exit(1)
    log.info("Modo %s", settings.trading_mode)
    if not page.Page().is_built:
        log.warning(page.NOT_BUILT)
    if not is_local(settings):
        log.warning("La página no tiene contraseña: cualquiera que llegue a %s puede operar.", settings.host)
    config = uvicorn.Config(
        create_app(settings, start), lifespan="on", log_level="warning", timeout_graceful_shutdown=CLOSING_SECONDS
    )
    try:
        uvicorn.Server(config).run(sockets=[listener])
    except KeyboardInterrupt:  # uvicorn lo repite después de cerrar
        log.info("Programa cerrado")


def main() -> None:
    configure_logging()
    serve(get_settings())


if __name__ == "__main__":
    main()
