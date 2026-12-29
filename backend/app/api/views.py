"""Convierte lo que dan los servicios en lo que se envía a la página. Los campos están en `schemas`."""

from collections.abc import Iterable, Mapping
from dataclasses import fields
from typing import Any

from app.api.schemas.agents import AutoAgent, BacktestView, IctAgent, PatternsAgent, StrategyAgent, ZonesAgent
from app.api.schemas.charts import Candle
from app.api.schemas.daily import DailyGroup, DailyResponse, Day, OperatedDay, OperatedGroup
from app.api.schemas.history import HistoryItem
from app.api.schemas.trades import LotResponse, PositionItem, SignalItem, TelegramAgent, TelegramItem, TelegramView
from app.domain import backtest, exits, ict, patterns, youtube, zones
from app.domain.models import AgentName, Bar, Signal, TelegramTrade
from app.services.agent_service import AgentRules
from app.services.backtest_service import BacktestState
from app.services.daily_service import DailyReport
from app.services.history_service import HistoryRow
from app.services.page_state import TelegramState, ZonesState
from app.services.position_monitor import ExternalPosition
from app.services.signal_service import SignalService


def attributes(item: Any) -> dict[str, Any]:
    """Los campos de un dataclass, sin copiar lo que contienen."""
    return {field.name: getattr(item, field.name) for field in fields(item)}


# ---------- Operaciones ----------


def lot_of(book: SignalService) -> LotResponse:
    spec = book.spec
    return LotResponse(
        symbol=book.symbol, lot=book.lot, min=spec.volume_min, max=spec.volume_max, step=spec.volume_step
    )


def signal_item(signal: Signal) -> SignalItem:
    return SignalItem.model_validate({**attributes(signal), "in_doubt": signal.opening is not None})


def signal_items(signals: Iterable[Signal]) -> list[SignalItem]:
    return [signal_item(signal) for signal in signals]


def position_items(positions: Iterable[ExternalPosition]) -> list[PositionItem]:
    return [PositionItem(**attributes(p.position), prob_live=p.probability) for p in positions]


def telegram_item(trade: TelegramTrade) -> TelegramItem:
    return TelegramItem.model_validate(trade)


def telegram_view(state: TelegramState, enabled: bool) -> TelegramView:
    status = state.status
    return TelegramView(
        agent=TelegramAgent(
            status=status.status, message=status.message, channels=sorted(status.channels), enabled=enabled
        ),
        items=[telegram_item(trade) for trade in state.trades],
        profile=state.profile,
    )


# ---------- Agentes ----------


def patterns_agent(enabled: bool) -> PatternsAgent:
    return PatternsAgent(
        enabled=enabled,
        timeframes=list(patterns.TIMEFRAMES),
        rsi_on=patterns.RSI_ON,
        max_spread_atr=patterns.MAX_SPREAD_ATR,
        exit=exits.describe(),
        setups={key: patterns.SETUP_NAMES[key] for key in patterns.PATTERNS},
    )


def auto_agent(enabled: bool, rules: AgentRules) -> AutoAgent:
    return AutoAgent(
        enabled=enabled, min_probability=rules.min_probability, min_samples=rules.min_samples, gate=rules.gate
    )


def zones_agent(state: ZonesState, enabled: bool, rules: AgentRules) -> ZonesAgent:
    return ZonesAgent(
        enabled=enabled,
        ready=state.ready,
        days=zones.AGENT_DAYS,
        timeframes=list(zones.ZONE_TIMEFRAMES),
        entry_timeframes=list(zones.CONFIRM_BARS),
        gate=rules.gate,
        max_spread_atr=patterns.MAX_SPREAD_ATR,
        exit=exits.describe(),
        count=sum(state.active.values()),
        counts=dict(state.active),
        min_checks=zones.MIN_CHECKS,
    )


def ict_agent(symbols: Iterable[str], enabled: bool, rules: AgentRules) -> IctAgent:
    return IctAgent(
        enabled=enabled,
        gate=rules.gate,
        symbols=[symbol for symbol in symbols if ict.applies(symbol)],
        timeframe=ict.TIMEFRAME,
        session=list(ict.SESSION_HOURS),
        target_r=ict.TARGET_R,
        break_even_r=ict.BREAK_EVEN_R,
    )


def strategy_agents(
    symbols: Iterable[str], enabled: Mapping[AgentName, bool], rules: AgentRules
) -> list[StrategyAgent]:
    names = list(symbols)
    return [
        StrategyAgent(
            agent=strategy.agent,
            name=strategy.name,
            video=strategy.video,
            enabled=enabled[strategy.agent],
            gate=rules.gate,
            symbols=[symbol for symbol in names if strategy.applies(symbol)],
            timeframe=strategy.timeframe,
            close_hour=None if strategy.close_minute is None else strategy.close_minute // 60,
        )
        for strategy in youtube.STRATEGIES
    ]


def backtest_view(state: BacktestState, rules: AgentRules, *, require_telegram: bool) -> BacktestView:
    return BacktestView(
        ready=state.ready,
        gate=rules.gate,
        require_telegram=require_telegram,
        min_trades=backtest.MIN_TRADES,
        confidence=backtest.CONFIDENCE,
        bootstrap=backtest.BOOTSTRAP,
        random_runs=backtest.RANDOM_RUNS,
        symbols=dict(state.symbols),
        telegram=state.channels,
    )


# ---------- Cuenta y velas ----------


def daily_view(report: DailyReport) -> DailyResponse:
    groups = {
        name: DailyGroup(days=[Day.model_validate(day) for day in days], currency=report.currency)
        for name, days in report.account.items()
    }
    operated = [OperatedDay(date=day.isoformat(), **attributes(totals)) for day, totals in report.operated]
    return DailyResponse(
        all=groups["all"],
        mobile=groups["mobile"],
        telegram=groups["telegram"],
        operated=OperatedGroup(days=operated, currency=report.operated_currency),
    )


def history_item(row: HistoryRow) -> HistoryItem:
    trade, strategy = row.trade, row.strategy
    values: Mapping[str, Any] = {
        **attributes(trade),
        **attributes(row),
        "side": "buy" if trade.side == "long" else "sell",
        "open": trade.is_open,
        "strategy": strategy and strategy.key,
        "strategy_name": strategy and strategy.name,
        "timeframe": strategy and strategy.timeframe,
    }
    unknown = [name for name in ("detail", "tps") if values[name] is None]
    return HistoryItem.model_validate({name: value for name, value in values.items() if name not in unknown})


def candles(bars: Iterable[Bar]) -> list[Candle]:
    return [Candle.model_validate(bar) for bar in bars]
