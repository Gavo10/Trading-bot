"""Los servicios montados sobre el broker falso, como los montará la aplicación."""

import json
from collections.abc import Mapping
from dataclasses import asdict
from pathlib import Path
from typing import Any

from app.domain.models import AgentName, Signal
from app.domain.results import MonteCarlo
from app.repositories.history_csv import SignalHistory
from app.repositories.odds import OddsRepository
from app.repositories.paths import DataPaths
from app.repositories.settings import AgentRepository, LotRepository
from app.repositories.signals import SIGNAL_CODEC, SignalRepository
from app.services.agent_service import AgentRules, AgentService
from app.services.exit_manager import ExitManager
from app.services.market_scanner import MarketScanner
from app.services.order_service import CloseGroup, OrderService
from app.services.position_monitor import PositionMonitor
from app.services.signal_service import Decision, SignalService
from app.services.trading_cycle import TradingCycle
from tests.characterization.service_cases import Clock, backtest_result
from tests.fakes.broker import FakeBroker
from tests.fakes.market import GOLD

SYMBOL = "XAUUSD"


class ServiceDesk:
    """Cumple `service_cases.Desk`. Con `restart` los servicios se crean de nuevo con lo que haya en el disco."""

    def __init__(
        self,
        folder: Path,
        signals: list[dict[str, Any]],
        *,
        auto: bool = False,
        simulated: bool = False,
        rules: AgentRules | None = None,
    ) -> None:
        self.paths = DataPaths(folder, SYMBOL)
        self.broker, self.clock = FakeBroker(), Clock()
        self.simulated, self._rules = simulated, rules
        self._results: dict[tuple[str, str], MonteCarlo] | None = None
        self.paths.signals(SYMBOL).write_text(json.dumps(signals), encoding="utf-8")
        if auto:
            self.paths.agents.write_text('{"auto": true}', encoding="utf-8")
        LotRepository(self.paths.lots, SYMBOL).set(SYMBOL, 0.03)
        self.restart()

    def restart(self) -> None:
        self.book = SignalService(
            symbol=SYMBOL,
            spec=GOLD,
            is_main=True,
            simulated=self.simulated,
            repository=SignalRepository(self.paths.signals(SYMBOL)),
            history=SignalHistory(self.paths.signal_history),
            lot_repository=LotRepository(self.paths.lots, SYMBOL),
            clock=self.clock,
        )
        odds = OddsRepository(self.paths.odds)
        self.orders = OrderService(self.broker, self.broker, [self.book], odds)
        self.agents = AgentService(
            AgentRepository(self.paths.agents),
            {SYMBOL: self.book},
            self.orders,
            self._backtest,
            self._rules,
            self.clock,
        )
        self.exits = ExitManager(self.broker, self.broker, self.orders, self.clock)
        self.monitor = PositionMonitor(self.broker, self.broker, self.orders, [self.book], odds)
        self.scanner = MarketScanner(self.broker, self.book)
        self._cycle = TradingCycle([self.scanner], self.orders, self.agents, self.exits, self.monitor)

    def _backtest(self, symbol: str) -> Mapping[tuple[str, str], MonteCarlo] | None:
        return self._results

    @property
    def signal(self) -> Signal:
        """La única señal del caso."""
        (only,) = self.stored()
        return self.book.get(only["id"])

    async def cycle(self) -> Any:
        await self._cycle.review(self.scanner)
        return [[e.position.ticket, e.probability] for e in self.monitor.external.get(SYMBOL, [])]

    async def accept(self, signal_id: str) -> None:
        await self.orders.open_signal(self.book, signal_id)

    async def close(self, signal_id: str) -> None:
        await self.orders.close_signal(self.book, signal_id)

    async def decide(self, signal_id: str, action: Decision) -> None:
        self.book.decide(signal_id, action)

    async def close_at(self, signal_id: str, tp: int | None) -> None:
        await self.orders.set_close_at(self.book, signal_id, tp)

    async def close_at_all(self, tp: int | None) -> Any:
        failures = await self.agents.set_close_at_all(SYMBOL, tp)
        return [f"#{failure.tickets[0]}: {failure.message}" for failure in failures]

    async def close_external(self, ticket: int) -> None:
        await self.orders.close_position(GOLD, ticket)
        await self.monitor.refresh_external(self.book, force=True)

    async def close_group(self, which: CloseGroup) -> Any:
        result = await self.orders.close_group(GOLD, which)
        await self.monitor.refresh_external(self.book, force=True)
        return [result.closed, result.pnl, result.gone, [asdict(failure) for failure in result.failures]]

    async def set_agent(self, name: AgentName, enabled: bool) -> None:
        self.agents.set_enabled(name, enabled)

    def set_lot(self, lot: float) -> None:
        self.book.set_lot(lot)

    def set_verdicts(self, verdicts: dict[tuple[str, str], str] | None) -> None:
        self._results = verdicts and {key: backtest_result(verdict) for key, verdict in verdicts.items()}  # type: ignore[assignment]

    def stored(self) -> list[dict[str, Any]]:
        """Lo que hay en memoria, con la forma del archivo."""
        return [SIGNAL_CODEC.encode(signal) for signal in self.book._signals.values()]

    def views(self) -> dict[str, Any]:
        scanner = self.scanner
        return {
            "zonas listas": scanner.zones_ready,
            "zonas vigentes": scanner.active_zones,
            "zonas": dict(scanner.chart_zones),
            "esperan": [item for tf in ("M15", "M30", "H1") for item in scanner.watch[tf]],
            "tendencias": {tf: scanner.trends[tf] for tf in ("M15", "M30", "H1", "H4")},
            "niveles": dict(scanner.levels),
            "visibles": [signal.id for signal in self.book.visible()],
        }
