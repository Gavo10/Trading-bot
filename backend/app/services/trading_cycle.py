"""El bucle de fondo: revisa cada símbolo por turnos."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence

from app.repositories.broker.errors import BrokerConnectionError
from app.services.agent_service import AgentService
from app.services.exit_manager import ExitManager
from app.services.market_scanner import MarketScanner
from app.services.order_service import OrderService
from app.services.position_monitor import PositionMonitor

log = logging.getLogger(__name__)

INTERVAL = 2.0  # segundos entre vueltas


class TradingCycle:
    def __init__(
        self,
        scanners: Sequence[MarketScanner],
        orders: OrderService,
        agents: AgentService,
        exit_manager: ExitManager,
        monitor: PositionMonitor,
    ) -> None:
        self._scanners, self._orders, self._agents, self._exits, self._monitor = (
            *(scanners, orders, agents, exit_manager),
            monitor,
        )

    async def run(self) -> None:
        while True:
            for scanner in self._scanners:
                await self.review(scanner)
            await asyncio.sleep(INTERVAL)

    async def review(self, scanner: MarketScanner) -> None:
        """Una vuelta de un símbolo. El orden importa: las órdenes en duda se aclaran antes de que los agentes abran
        nada y antes de listar las posiciones ajenas. Un fallo en un paso no impide los demás."""
        book = scanner.book
        steps: tuple[tuple[str, Callable[[], Awaitable[object]]], ...] = (
            ("buscar señales", scanner.scan),
            ("comprobar órdenes en duda", lambda: self._orders.settle_openings(book)),
            ("abrir con los agentes", lambda: self._agents.run(book)),
            ("gestionar las salidas", lambda: self._exits.manage(book)),
            ("seguir las posiciones", lambda: self._monitor.update(book)),
        )
        for what, step in steps:
            await self._try(book.symbol, what, step)
        if not self._orders.busy:  # la señal de una orden en curso no se puede quitar
            book.sweep()
        await self._try(book.symbol, "leer las posiciones", lambda: self._monitor.refresh_external(book))

    @staticmethod
    async def _try(symbol: str, what: str, step: Callable[[], Awaitable[object]]) -> None:
        try:
            await step()
        except BrokerConnectionError as error:
            log.warning("%s: no se pudo %s: %s", symbol, what, error)
        except Exception:
            log.exception("%s: error al %s", symbol, what)
