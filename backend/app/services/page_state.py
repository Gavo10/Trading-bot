"""Lo que enseña la página y ya está en memoria: se puede leer en cada vuelta sin preguntar a MetaTrader."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypedDict

from app.domain import patterns
from app.domain.broker import Account
from app.domain.models import CHART_TIMEFRAMES, AgentSettings, Bar, Signal, TelegramTrade
from app.domain.results import ChartLevels, Profile, PublicZone, Trend, WatchItem
from app.repositories.telegram_client import MessageSource, TelegramStatus
from app.services.agent_service import AgentService
from app.services.alerts import Alert
from app.services.backtest_service import BacktestService, BacktestState
from app.services.daily_service import DailyReport, DailyService
from app.services.market_scanner import MarketScanner
from app.services.position_monitor import ExternalPosition, PositionMonitor
from app.services.telegram_book import TelegramBook


@dataclass(frozen=True, slots=True)
class TelegramState:
    status: TelegramStatus
    trades: list[TelegramTrade]
    profile: Profile | None


@dataclass(frozen=True, slots=True)
class ZonesState:
    """`active`: zonas vigentes de cada símbolo en las que se buscan entradas."""

    ready: bool
    active: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class WatchState:
    """Qué esperan los patrones y la tendencia de cada temporalidad."""

    items: list[WatchItem]
    trends: Mapping[str, Trend]


class Update(TypedDict, total=False):
    """Solo lo que ha cambiado. `zones`: las de la temporalidad que se mira; `bars`: las dos últimas velas, o las que
    falten."""

    broker_connected: bool
    bars: list[Bar]
    account: Account
    daily: DailyReport
    signals: list[Signal]
    positions: list[ExternalPosition]
    telegram: TelegramState
    agents: AgentSettings
    backtest: BacktestState
    zones_agent: ZonesState
    zones: list[PublicZone]
    watch: WatchState
    levels: Mapping[str, ChartLevels]
    alerts: list[Alert]


class PageState:
    """`scanners`: por símbolo, el principal primero."""

    def __init__(
        self,
        scanners: Mapping[str, MarketScanner],
        monitor: PositionMonitor,
        agents: AgentService,
        telegram: TelegramBook,
        source: MessageSource,
        backtests: BacktestService,
        daily: DailyService,
    ) -> None:
        self._scanners, self._monitor, self._agents = scanners, monitor, agents
        self._telegram, self._source, self._backtests, self._daily = telegram, source, backtests, daily

    def signals(self) -> dict[str, list[Signal]]:
        return {symbol: scanner.book.visible() for symbol, scanner in self._scanners.items()}

    def trades(self) -> list[TelegramTrade]:
        return self._telegram.visible()

    def telegram(self, trades: list[TelegramTrade] | None = None) -> TelegramState:
        """`trades`: las visibles, si ya se tienen."""
        trades = self.trades() if trades is None else trades
        return TelegramState(self._source.status, trades, self._backtests.profile)

    def zones_agent(self) -> ZonesState:
        scanners = self._scanners
        return ZonesState(
            all(scanner.zones_ready for scanner in scanners.values()),
            {symbol: scanner.active_zones for symbol, scanner in scanners.items()},
        )

    def common(self, trades: list[TelegramTrade]) -> Update:
        """Lo que es igual en todas las páginas."""
        update: Update = {
            "telegram": self.telegram(trades),
            "agents": self._agents.settings,
            "backtest": self._backtests.state(),
            "zones_agent": self.zones_agent(),
        }
        if self._daily.report is not None:
            update["daily"] = self._daily.report
        return update

    def of_symbol(self, symbol: str, signals: list[Signal]) -> Update:
        scanner = self._scanners[symbol]
        items = [item for tf in patterns.TIMEFRAMES for item in scanner.watch.get(tf, ())]
        trends = {tf: trend for tf in CHART_TIMEFRAMES if (trend := scanner.trends.get(tf))}
        update: Update = {
            "signals": signals,
            "watch": WatchState(items, trends),
            "levels": dict(scanner.levels),
        }
        if (positions := self._monitor.external.get(symbol)) is not None:
            update["positions"] = positions
        return update

    def zones(self, symbol: str, timeframe: str) -> Update:
        zones = self._scanners[symbol].chart_zones.get(timeframe)
        return {} if zones is None else {"zones": zones}
