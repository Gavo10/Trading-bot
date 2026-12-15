"""Todos los servicios montados por `assembly`, sobre el broker falso y sin Telegram."""

import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any, cast

from app.assembly import create_services
from app.core.config import Settings, TradingMode
from app.domain.broker import Position
from app.domain.models import ChannelMessage, OddsBasis
from app.domain.telegram_lifecycle import advantage
from app.repositories.broker.factory import Broker
from app.repositories.broker.interface import MarketData, Trading
from app.repositories.signals import SIGNAL_CODEC
from app.repositories.telegram_client import TelegramStatus
from app.repositories.telegram_trades import TRADE_CODEC
from app.services.position_monitor import ExternalPosition
from tests.characterization import page_cases as cases
from tests.characterization.generate_page_reference import read_csv
from tests.characterization.service_cases import Clock, backtest_result
from tests.fakes.broker import FakeBroker


class FakeSource:
    """Telegram conectado, sin mensajes."""

    status = TelegramStatus("connected", "Conectado", ("PULSE",))

    async def run(self, on_message: Callable[[ChannelMessage], Awaitable[None]]) -> None: ...


def make_settings(folder: Path, mode: TradingMode = "operar") -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        trading_mode=mode,
        data_dir=folder,
        symbol=cases.MAIN,
        extra_symbols=(cases.OTHER,),
        telegram_channels=cases.CHANNELS,
    )


class ServicePage:
    """Cumple `page_cases.PageDesk`. Con `restart`, los servicios se crean de nuevo con lo que haya en el disco."""

    def __init__(
        self,
        folder: Path,
        *,
        mode: TradingMode = "operar",
        market: MarketData | None = None,
        trading: Trading | None = None,
    ) -> None:
        self.broker, self.clock = FakeBroker(), Clock()
        self._settings = make_settings(folder, mode)
        self._broker = Broker(market or self.broker, trading or self.broker)
        self.folder = folder / "simulado" if mode == "simulado" else folder
        self.restart()
        self.services.agents.set_enabled("telegram", True)
        for book in self.services.books.values():
            book.set_lot(0.03)

    def restart(self) -> None:
        self.services = create_services(self._settings, self._broker, cases.SPECS, FakeSource(), self.clock)
        for book in self.services.books.values():
            book.latest_time = cases.LATEST_BAR
        self._page: Any = None

    @property
    def telegram(self) -> Any:
        return self.services.telegram_book

    # ---------- Telegram ----------

    async def cycle(self) -> None:
        await self.services.telegram.review()

    async def message(
        self, msg_id: int, text: str, *, age: float = 5, channel: str = cases.PULSE, chat: int = cases.CHAT
    ) -> None:
        await self.services.telegram.receive(ChannelMessage(chat, channel, msg_id, text, self.clock() - age))

    async def close_telegram(self, trade_id: str) -> None:
        await self.services.orders.close_signal(self.telegram, trade_id)

    async def telegram_close_at(self, trade_id: str, tp: int | None) -> None:
        await self.services.orders.set_close_at(self.telegram, trade_id, tp)

    def set_enabled(self, enabled: bool) -> None:
        self.services.agents.set_enabled("telegram", enabled)

    def set_profile(self, matched: int) -> None:
        self.telegram.advantage = advantage(cast(Any, {"matched": matched, "tp1_rate": 0.7, "random_tp1_rate": 0.5}))

    def set_channel_verdicts(self, verdicts: dict[str, str] | None) -> None:
        backtests = cast(Any, self.services.backtests)
        backtests.require_profitable = True
        backtests._channels = verdicts and {name: backtest_result(value) for name, value in verdicts.items()}

    def stored(self) -> list[dict[str, Any]]:
        trades = self.telegram._trades.values()
        return [
            cases.comparable_trade(TRADE_CODEC.encode(trade))
            for trade in trades
            if trade.reason != cases.COMPLETED_NOTICE
        ]

    async def visible(self) -> list[str]:
        return [trade.id for trade in self.telegram.visible()]

    async def csv(self) -> list[list[str]]:
        return read_csv(self.folder / "registros" / "historial_telegram.csv")

    # ---------- Consultas ----------

    def set_signals(self, symbol: str, signals: list[dict[str, Any]]) -> None:
        self.services.books[symbol]._signals = {raw["id"]: SIGNAL_CODEC.decode(raw) for raw in signals}

    def set_external(self, probabilities: dict[int, float | None]) -> None:
        position = Position(0, "long", 0.01, 2650.0, 0.0, 0.0, 0.0, 0, "mobile")
        self.services.monitor.external[cases.MAIN] = [
            ExternalPosition(replace(position, ticket=ticket), value) for ticket, value in probabilities.items()
        ]

    def record_odds(self, ticket: int, probability: float, basis: OddsBasis) -> None:
        self.services.history._odds.record(ticket, probability, basis)

    async def history(self) -> Any:
        history = await self.services.history.read()
        rows = []
        for row in history.rows:
            strategy, name, timeframe = row.strategy or (None, None, None)
            fields = {**asdict(row.trade), **asdict(row), "open": row.trade.is_open}
            fields |= {"strategy": strategy, "strategy_name": name, "timeframe": timeframe}
            rows.append({key: value for key, value in fields.items() if key not in ("trade", "is_open")})
        return {**asdict(history), "rows": rows}

    async def trade_bars(self, symbol: str, start: int, end: int | None, timeframe: str | None) -> Any:
        chart = await self._charts.trade_bars(symbol, start, end, timeframe)
        return {**asdict(chart), "symbol": symbol, "requested": timeframe, "bars": summary(chart.bars)}

    @property
    def _charts(self) -> Any:
        async def no_wait(_: float) -> None: ...

        charts = cast(Any, self.services.charts)
        charts._sleep = no_wait
        return charts

    async def older_bars(self, timeframe: str, before: int, count: int) -> Any:
        older = await self._charts.older_bars(cases.SPECS[cases.MAIN].name, timeframe, before, count)
        return {"bars": summary(older.bars), "max_bars": older.max_bars}

    def set_fibonacci(self, timeframe: str, start: int) -> None:
        self._charts._scanners[cases.MAIN].levels = {timeframe: {"fib": {"a": {"time": start}}}}

    async def fibonacci(self, timeframe: str) -> Any:
        chart = await self._charts.fibonacci(timeframe)
        return {"fib": chart.fib, "bars": summary(chart.bars)}

    async def daily(self) -> Any:
        report = await self.services.daily.refresh()
        if report is None:
            return None
        groups = {name: {"days": days, "currency": report.currency} for name, days in report.account.items()}
        days = [{"date": day.isoformat(), **asdict(totals)} for day, totals in report.summary.operated]
        operated = {"days": days, "currency": report.summary.currency}
        return {**groups, "operated": operated, "excel": report.summary.saved}

    async def backtest(self, messages: list[dict[str, Any]]) -> Any:
        path = self._settings.data_dir / "registros" / "telegram_mensajes.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(messages), encoding="utf-8")
        backtests = cast(Any, self.services.backtests)
        backtests._next_at[cases.OTHER], backtests._lots[cases.OTHER] = float("inf"), 0.03  # solo el principal
        await backtests.refresh_due()
        state = backtests.state()
        return {
            "profile": backtests.profile,
            "advantage": self.telegram.advantage,
            **{"ready": state.ready, "symbols": state.symbols, "telegram": state.channels},
            "study": backtests.study,
        }

    async def open_page(self, symbol: str) -> None:
        self._page = self.services.feed.subscribe(symbol).__enter__()

    async def alerts(self) -> Any:
        page = cast(Any, self.services.feed)._page
        found = self._page.alerts.collect(page.signals(), page.trades(), self.clock())
        return [[a.symbol, a.item.id, a.ttl, cases.SPECS[a.symbol].digits] for a in found]


def summary(bars: list[Any]) -> list[int]:
    return [len(bars), bars[0].time, bars[-1].time] if bars else []
