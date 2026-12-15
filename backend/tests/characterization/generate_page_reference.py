"""Genera la referencia de Telegram, el historial, las velas sueltas y los avisos con el `server.py` original.

Uso, desde `backend/`: python -m tests.characterization.generate_page_reference <repositorio original>

Como `generate_services_reference`, extrae el commit fijado a una carpeta temporal, toma de `server.py` solo las
funciones de SERVER_NAMES y sustituye MetaTrader por el broker falso. No lee el `.env` ni conecta con Telegram.
"""

import argparse
import ast
import asyncio
import csv
import importlib
import json
import re
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

from pydantic import BaseModel

from app.domain.models import TIMEFRAME_SECONDS
from app.repositories.broker.errors import OrderOutcomeUnknownError, OrderRejectedError
from tests.characterization import page_cases as cases
from tests.characterization import reference
from tests.characterization.generate_reference import COMMIT, extract
from tests.characterization.generate_services_reference import (
    _client,
    _defined_name,
    _HTTPError,
    _route,
    _StrictLog,
    _TradeError,
)
from tests.characterization.service_cases import Clock, backtest_result
from tests.fakes.broker import FakeBroker

NAME = "page"
MODULES = (
    *("backtest", "broker_time", "exits", "levels", "signals", "telegram_parser", "telegram_profile", "trade_odds"),
    *("zones", "signal_book", "signal_history", "telegram_book", "telegram_agent", "excel_log"),
    "lot_settings",
)
SERVER_NAMES = {
    *("Market", "Timer", "market_for", "publish_telegram", "telegram_comment", "execute_telegram", "TELEGRAM_INTERVAL"),
    *("telegram_advantage", "manage_telegram_trade", "_telegram_loop", "channel_not_profitable", "_verdict_reason"),
    *(
        "CloseAtIn",
        "apply_close_at",
        "close_at_locked",
        "close_and_confirm",
        "telegram_close_at",
        "close_telegram_trade",
        "MODIFY_RETRY",
    ),
    *("refresh_tg_profile", "refresh_backtest", "publish_backtest", "BACKTEST_BARS", "BACKTEST_EVERY", "AGENT_GATE"),
    *("TG_PROFILE_M1", "_known_trades", "account_history", "server_clock", "TRADE_CHART_TIMEFRAMES"),
    *("TRADE_CHART_SECONDS", "TRADE_CHART_SPAN", "TRADE_CHART_BEFORE", "TRADE_CHART_AFTER", "TRADE_CHART_MAX_BARS"),
    *("trade_bars", "_BOT_COMMENT", "_channel_key", "telegram_channel_names", "trade_strategy", "measured_offset"),
    *("vantage_offset", "server_to_utc", "utc_offset", "older_bars", "OLDER_BARS_CHUNK"),
    *("fibonacci_view", "FIB_CHART_BARS", "FIB_CHART_MAX"),
    *("refresh_daily", "ALERT_SECONDS", "ALERT_TELEGRAM_AGE", "OtherAlerts"),
}


class _PassOverError(Exception):
    """Corta el bucle del original al acabar una vuelta."""


async def _stop(_: float) -> None:
    raise _PassOverError


async def _no_wait(_: float) -> None: ...


@contextmanager
def _original(directory: Path) -> Iterator[dict[str, ModuleType]]:
    config = cast(ModuleType, SimpleNamespace(PROJECT_DIR=directory, Settings=object))
    fakes = {"mt5_client": cast(ModuleType, SimpleNamespace(SymbolSpec=object)), "config": config}
    with patch.dict(sys.modules, fakes), patch.object(sys, "path", [str(directory), *sys.path]):
        modules = {name: importlib.import_module(name) for name in MODULES}
        if any(Path(str(module.__file__)).resolve().parent != directory.resolve() for module in modules.values()):
            raise RuntimeError("Algún módulo no se ha cargado del commit extraído")
        yield modules


async def _mt5_call(function: Any, *args: Any, **_: Any) -> Any:
    try:
        return await function(*args)
    except (OrderRejectedError, OrderOutcomeUnknownError) as error:
        raise _TradeError(str(error)) from error


def _page_client(broker: FakeBroker) -> SimpleNamespace:
    client = _client(broker)

    async def open_position_at(*args: Any) -> dict[str, Any]:
        return asdict(await broker.open_at_levels(*args))

    async def server_time(name: str) -> int | None:
        quote = await broker.quote(name)
        return quote.time if quote else None

    async def bars_before(*args: Any) -> list[dict[str, Any]]:
        return [asdict(bar) for bar in await broker.bars_before(*args)]

    async def bars_range(*args: Any) -> list[dict[str, Any]]:
        return [asdict(bar) for bar in await broker.bars_range(*args)]

    async def account() -> dict[str, Any] | None:
        found = await broker.account()
        return asdict(found) if found else None

    async def trade_history() -> list[dict[str, Any]] | None:
        trades = await broker.trade_history()
        return None if trades is None else [{**asdict(t), "open": t.is_open} for t in trades]

    async def daily_results(*args: Any) -> dict[str, Any] | None:
        found = await broker.daily_results(*args)
        return {group: [asdict(day) for day in days] for group, days in found.items()} if found else None

    client.__dict__.update(
        open_position_at=open_position_at,
        server_time=server_time,
        get_bars_before=bars_before,
        get_bars_range=bars_range,
        max_chart_bars=broker.max_bars,
        get_account=account,
        get_trade_history=trade_history,
        get_account_daily_results=daily_results,
    )
    return client


class OriginalPage:
    def __init__(self, modules: dict[str, ModuleType], source: ast.Module, folder: Path) -> None:
        self.broker, self.clock = FakeBroker(), Clock()
        self._folder, self._modules = folder, modules
        self._csv, self._messages = folder / "telegram.csv", folder / "mensajes.json"
        self._time = SimpleNamespace(time=self.clock, perf_counter=time.perf_counter)
        self._agents = {"telegram": True}
        book = modules["telegram_book"].TelegramBook(folder / "telegram.json", self._csv, 2)
        history = modules["signal_history"].SignalHistoryCSV(folder / "senales.csv")
        summary = modules["excel_log"].DailySummary(folder / "todas.xlsx", folder / "operadas.xlsx", "USD")
        agent = SimpleNamespace(info=dict)
        self._state = SimpleNamespace(
            **{"agents": self._agents, "tg_book": book, "tg_agent": agent, "telegram": None, "tg_profile": None},
            **{"trade_lock": asyncio.Lock(), "tg_retry_at": {}, "tg_backtest": None, "backtest_view": None},
            **{"fib_study": None, "daily": None, "daily_lock": asyncio.Lock(), "history": history},
            **{"summary": summary, "summary_key": None, "signals_days": None, "account_days": None},
            odds=modules["trade_odds"].OddsLog(folder / "probabilidades.json"),
        )
        self._server: dict[str, Any] = {
            **modules,
            **{"asyncio": self._asyncio(_no_wait), "time": self._time, "log": _StrictLog("original"), "re": re},
            **{"BaseModel": BaseModel, "HTTPException": _HTTPError, "mt5_client": _page_client(self.broker)},
            **{"mt5_call": _mt5_call, "TelegramBook": modules["telegram_book"].TelegramBook, "CHART_DAYS": 7},
            **{"SignalBook": modules["signal_book"].SignalBook, "us_dst": modules["broker_time"].us_dst},
            **{"normalize": modules["telegram_agent"].normalize, "TELEGRAM_HISTORY_FILE": self._messages},
            **{"AUTO_REMOVE_SECONDS": modules["signal_book"].AUTO_REMOVE_SECONDS},
            **{"REQUIRE_PROFITABLE_TELEGRAM": False, "settings": SimpleNamespace(telegram_channels=cases.CHANNELS)},
            "app": SimpleNamespace(state=self._state, get=_route, put=_route, post=_route),
        }
        self._server |= self._replacements()
        exec(compile(source, "server.py", "exec"), self._server)
        self._state.markets = {symbol: self._market(symbol) for symbol in cases.SPECS}
        self._state.main = self._state.markets[cases.MAIN]
        self._alerts: Any = None
        self._server["publish_telegram"]()

    def _replacements(self) -> dict[str, Any]:
        """Lo que cambia `generate_contract_reference` antes de cargar `server.py`."""
        return {}

    @staticmethod
    def _asyncio(sleep: Any) -> SimpleNamespace:
        return SimpleNamespace(to_thread=asyncio.to_thread, Lock=asyncio.Lock, Task=asyncio.Task, sleep=sleep)

    def _market(self, symbol: str) -> Any:
        spec, is_main = cases.SPECS[symbol], symbol == cases.MAIN
        book = self._modules["signal_book"].SignalBook(
            *(self._folder / f"{symbol}.json", self._state.history, spec.point, spec.digits, spec.contract_size),
            *(TIMEFRAME_SECONDS, symbol, "" if is_main else f"{symbol}-", spec.volume_min, spec.volume_step),
        )
        market = self._server["Market"](symbol, spec, book, 0.03, is_main)
        market.signals = book.public()
        book._latest_time = cases.LATEST_BAR
        return market

    async def _call(self, name: str, *args: Any) -> Any:
        with patch.object(self._modules["telegram_book"], "time", self._time):
            return await self._server[name](*args)

    # ---------- Telegram ----------

    async def cycle(self) -> None:
        self._server["asyncio"] = self._asyncio(_stop)
        try:
            await self._call("_telegram_loop")
        except _PassOverError:
            self._server["asyncio"] = self._asyncio(_no_wait)

    async def message(self, msg_id: int, text: str, *, age: float, channel: str, chat: int) -> None:
        """Lo que hace `TelegramAgent._on_event`."""
        agent = self._modules["telegram_agent"].TelegramAgent(
            *(None, self._state.tg_book, lambda: self._agents["telegram"]),
            *(lambda signal: self._call("execute_telegram", signal), self._server["publish_telegram"]),
        )
        agent._channels = {chat: channel}
        date = datetime.fromtimestamp(self.clock() - age, UTC)
        with patch.object(self._modules["telegram_book"], "time", self._time):
            await agent._on_event(
                SimpleNamespace(chat_id=chat, message=SimpleNamespace(id=msg_id, message=text, date=date))
            )

    async def close_telegram(self, trade_id: str) -> None:
        await self._call("close_telegram_trade", trade_id)

    async def telegram_close_at(self, trade_id: str, tp: int | None) -> None:
        await self._call("telegram_close_at", trade_id, SimpleNamespace(tp=tp))

    def set_enabled(self, enabled: bool) -> None:
        self._agents["telegram"] = enabled

    def set_profile(self, matched: int) -> None:
        self._state.tg_profile = {"matched": matched, "tp1_rate": 0.7, "random_tp1_rate": 0.5}

    def set_channel_verdicts(self, verdicts: dict[str, str] | None) -> None:
        self._server["REQUIRE_PROFITABLE_TELEGRAM"] = True
        self._state.tg_backtest = verdicts and {name: backtest_result(value) for name, value in verdicts.items()}

    def stored(self) -> list[dict[str, Any]]:
        return [cases.comparable_trade(trade) for trade in self._state.tg_book.all_items()]

    async def visible(self) -> list[str]:
        return [trade["id"] for trade in self._state.tg_book.public()]

    async def csv(self) -> list[list[str]]:
        return read_csv(self._csv)

    # ---------- Consultas ----------

    def set_signals(self, symbol: str, signals: list[dict[str, Any]]) -> None:
        market = self._state.markets[symbol]
        market.book._signals = {signal["id"]: signal for signal in signals}
        market.signals = market.book.public()

    def set_external(self, probabilities: dict[int, float | None]) -> None:
        self._state.main.positions = [{"ticket": key, "prob_live": value} for key, value in probabilities.items()]

    def record_odds(self, ticket: int, probability: float, basis: Any) -> None:
        self._state.odds.record(ticket, probability, basis)

    async def history(self) -> Any:
        result = await self._call("account_history")
        rows = [{name: row.get(name) for name in ("detail", "tps")} | row for row in result["rows"]]
        return {**result, "rows": [{k: v for k, v in row.items() if k != "is_open"} for row in rows]}

    async def trade_bars(self, *args: Any) -> Any:
        result = await self._call("trade_bars", *args)
        return {**result, "bars": summary(result["bars"])}

    async def older_bars(self, *args: Any) -> Any:
        result = await self._call("older_bars", *args)
        return {"bars": summary(result["bars"]), "max_bars": result.get("max_bars")}

    def set_fibonacci(self, timeframe: str, start: int) -> None:
        self._state.main.book.levels = {timeframe: {"fib": {"a": {"time": start}}}}

    async def fibonacci(self, timeframe: str) -> Any:
        result = await self._call("fibonacci_view", timeframe)
        return {"fib": result["fib"], "bars": summary(result["bars"])}

    async def daily(self) -> Any:
        result = await self._call("refresh_daily")
        return result and {**result, "excel": result["excel"]["ok"]}

    async def backtest(self, messages: list[dict[str, Any]]) -> Any:
        self._messages.write_text(json.dumps(messages), encoding="utf-8")
        main = self._state.main
        await self._call("refresh_tg_profile", main)
        with patch.object(self._modules["levels"], "time", self._time):
            await self._call("refresh_backtest", main)
        view = self._state.backtest_view
        return {
            "profile": self._state.tg_profile,
            "advantage": self._server["telegram_advantage"](),
            **{name: view[name] for name in ("ready", "symbols", "telegram")},
            "study": self._state.fib_study,
        }

    async def open_page(self, symbol: str) -> None:
        self._alerts = self._server["OtherAlerts"](self._state.markets[symbol])

    async def alerts(self) -> Any:
        return [[alert["symbol"], alert["id"], alert["ttl"], alert["digits"]] for alert in self._alerts.collect()]


def summary(bars: list[dict[str, Any]]) -> list[int]:
    """Cuántas velas, y la hora de la primera y la última."""
    return [len(bars), bars[0]["time"], bars[-1]["time"]] if bars else []


def read_csv(path: Path) -> list[list[str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = [{k: v for k, v in row.items() if not k.startswith("fecha")} for row in csv.DictReader(file)]
    return [list(row.values()) for row in rows]


async def play(desk: cases.PageDesk, name: str) -> list[dict[str, Any]]:
    recorder = cases.PageRecorder(desk)  # type: ignore[arg-type]
    await (cases.CASES | cases.FIXED)[name](recorder)
    return recorder.steps


def generate(repository: Path, output: Path) -> None:
    results = {}
    with tempfile.TemporaryDirectory(prefix="tradebot-original-") as temporary:
        directory = Path(temporary) / "original"
        directory.mkdir()
        extract(repository, directory)
        source = ast.parse((directory / "server.py").read_text(encoding="utf-8"))
        source.body = [node for node in source.body if _defined_name(node) in SERVER_NAMES]
        if missing := SERVER_NAMES - {_defined_name(node) for node in source.body}:
            raise RuntimeError(f"No están en server.py: {', '.join(map(str, missing))}")
        with _original(directory) as modules:
            for number, name in enumerate(cases.CASES | cases.FIXED):
                folder = Path(temporary) / str(number)
                folder.mkdir()
                results[name] = asyncio.run(play(OriginalPage(modules, source, folder), name))
    output.mkdir(parents=True, exist_ok=True)
    reference.save(NAME, {"commit": COMMIT, "cases": results}, output)


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera la referencia de Telegram y de las consultas de la página.")
    parser.add_argument("repository", type=Path, help="carpeta del repositorio original")
    parser.add_argument("--output", type=Path, default=cases.REFERENCES_DIR)
    arguments = parser.parse_args()
    generate(arguments.repository, arguments.output)
    size = (arguments.output / f"{NAME}.json").stat().st_size
    sys.stdout.write(f"{len(cases.CASES | cases.FIXED)} situaciones, {size / 1024:.1f} KB\n")


if __name__ == "__main__":
    main()
