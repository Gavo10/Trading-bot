"""Vigila la conexión con el terminal de MetaTrader y la recupera, haya o no páginas abiertas."""

import asyncio
import logging

from app.domain.broker import TerminalStatus
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.broker.interface import MarketData

log = logging.getLogger(__name__)

INTERVAL = 1.0
RECONNECT_DELAY = 3.0


class ConnectionMonitor:
    def __init__(self, market: MarketData) -> None:
        self.status = TerminalStatus(responds=True, connected=True)
        self._market = market

    async def run(self) -> None:
        while True:
            await self.check()
            await asyncio.sleep(INTERVAL if self.status.responds else RECONNECT_DELAY)

    async def check(self) -> None:
        try:
            status = await self._market.terminal_status()
            if not status.responds and await self._market.reconnect():
                log.info("Conexión con MetaTrader recuperada")
                status = await self._market.terminal_status()
        except BrokerConnectionError as error:
            log.debug("MetaTrader no responde: %s", error)
            status = TerminalStatus(responds=False, connected=False)
        except Exception:
            log.exception("Error al comprobar la conexión con MetaTrader")
            status = TerminalStatus(responds=False, connected=False)
        if self.status.responds and not status.responds:
            log.warning("Se perdió la conexión con MetaTrader. Se reintenta cada %.0f segundos", RECONNECT_DELAY)
        self.status = status
