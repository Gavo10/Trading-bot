"""Arranque de la aplicación: `python -m app.main`."""

import logging

import uvicorn
from fastapi import FastAPI

from app.api import health
from app.core.config import get_settings
from app.core.logging import configure_logging

log = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(title="Tradebot con MetaTrader")
    app.include_router(health.router, prefix="/api")
    return app


def main() -> None:
    settings = get_settings()
    configure_logging()
    log.info("Modo %s en http://%s:%d", settings.trading_mode, settings.host, settings.port)
    uvicorn.run(create_app(), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
