"""Genera la referencia de los servicios: qué decide el `server.py` original con un broker falso.

Uso, desde `backend/`: python -m tests.characterization.generate_services_reference <repositorio original>

Igual que `generate_reference`, extrae el commit fijado a una carpeta temporal. No importa `server` ni `mt5_client`: de
`server` solo se toman las funciones de SERVER_NAMES, y `mt5_client` se sustituye por el broker falso.
"""

import argparse
import ast
import asyncio
import importlib
import json
import logging
import math
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, Literal, cast
from unittest.mock import patch

from pydantic import BaseModel

from app.domain.broker import ClosedStatus, OpenStatus
from app.domain.models import TIMEFRAME_SECONDS
from app.repositories.broker.errors import OrderOutcomeUnknownError, OrderRejectedError
from tests.characterization import reference
from tests.characterization import service_cases as cases
from tests.characterization.generate_reference import COMMIT, FORBIDDEN_MODULES, extract
from tests.fakes.broker import FakeBroker
from tests.fakes.market import GOLD

NAME = "services"
MODULES = ("backtest", "exits", "levels", "signals", "trade_odds", "zones", "signal_book", "signal_history")
SERVER_NAMES = {
    *("Market", "Timer", "market_for", "scan_market", "refresh_external_positions", "refresh_zones", "_zone_bars"),
    *("publish_zones", "publish_watch", "publish_levels", "_verdict_reason", "not_profitable", "strategy_busy"),
    *("run_agent", "manage_ladder", "manage_ladder_trade", "trail_trade", "execute_signal", "close_and_confirm"),
    *("close_signal", "CloseAtIn", "apply_close_at", "close_at_locked", "close_at_on_open", "put_close_at_all"),
    *("signal_close_at", "signal_action", "close_external_position", "CLOSE_GROUPS", "CloseTradesIn"),
    *("close_group_has", "close_trades", "apply_patterns_agent", "AgentIn", "put_agent", "AGENT_NAMES"),
    *("AGENT_TITLES", "SIGNAL_HISTORY", "ZONE_HISTORY", "CHART_ONLY_ZONES", "MODIFY_RETRY", "AUTO_MIN_PROBABILITY"),
    *("AUTO_MIN_SAMPLES", "AGENT_GATE", "TRAIL_MIN_STEP", "TRAIL_MAX_BARS", "TG_PROFILE_EVERY"),
}


class _TradeError(RuntimeError): ...


class _StrictLog(logging.Logger):
    """El original registra los errores de cada paso y sigue: aquí uno inesperado debe parar."""

    def exception(self, msg: object, *args: object, **_: Any) -> None:
        raise RuntimeError(str(msg) % args)


class _HTTPError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)


def _defined_name(node: ast.stmt) -> str | None:
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return node.name
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id
    return None


@contextmanager
def _original(directory: Path) -> Iterator[dict[str, ModuleType]]:
    with (
        patch.dict(sys.modules, {"mt5_client": cast(ModuleType, SimpleNamespace(SymbolSpec=object))}),
        patch.object(sys, "path", [str(directory), *sys.path]),
    ):
        modules = {name: importlib.import_module(name) for name in MODULES}
        if any(Path(str(module.__file__)).resolve().parent != directory.resolve() for module in modules.values()):
            raise RuntimeError("Algún módulo no se ha cargado del commit extraído")
        if found := [name for name in FORBIDDEN_MODULES if name in sys.modules]:
            raise RuntimeError(f"No se debe importar: {', '.join(found)}")
        yield modules


def _client(broker: FakeBroker) -> SimpleNamespace:
    """Las funciones de `mt5_client` sobre el broker falso."""
    openers = {1: "app", 2: "zones", 3: "auto"}

    async def bars(name: str, tf: str, count: int, *_: bool) -> list[dict[str, Any]]:
        return [asdict(bar) for bar in await broker.bars(name, tf, count)]

    async def quote(name: str) -> tuple[float, float] | None:
        now = await broker.quote(name)
        return (now.bid, now.ask) if now else None

    async def positions(name: str) -> list[dict[str, Any]] | None:
        found = await broker.positions(name)
        return None if found is None else [asdict(position) for position in found]

    async def position_status(ticket: int) -> dict[str, Any] | None:
        status = await broker.position_status(ticket)
        if isinstance(status, OpenStatus | ClosedStatus):
            return {"open": isinstance(status, OpenStatus), **asdict(status)}
        return None

    async def open_position(*args: Any) -> dict[str, Any]:
        *order, magic = args
        return asdict(await broker.open_by_distance(*order, openers[magic]))  # type: ignore[call-arg]

    return SimpleNamespace(
        **{"MAGIC": 1, "MAGIC_ZONES": 2, "MAGIC_AUTO": 3, "TradeError": _TradeError, "SymbolSpec": object},
        **{"TIMEFRAME_SECONDS": TIMEFRAME_SECONDS, "TIMEFRAMES": ("M1", "M15", "M30", "H1", "H4")},
        **{"get_bars": bars, "get_history": bars, "get_quote": quote, "get_positions": positions},
        **{"position_status": position_status, "open_position": open_position},
        **{"modify_position": broker.modify_position, "close_position": broker.close_position},
    )


async def _mt5_call(function: Any, *args: Any, **_: Any) -> Any:
    try:
        return await function(*args)
    except (OrderRejectedError, OrderOutcomeUnknownError) as error:  # el original no distingue
        raise _TradeError(str(error)) from error


def _route(*_: str) -> Callable[[Any], Any]:
    return lambda function: function


class OriginalDesk:
    def __init__(self, modules: dict[str, ModuleType], source: ast.Module, folder: Path, case: cases.Case) -> None:
        self.broker, self.clock = FakeBroker(), cases.Clock()
        path = folder / "senales.json"
        path.write_text(json.dumps(case.signals), encoding="utf-8")
        self._book_module = modules["signal_book"]
        self._time = SimpleNamespace(time=self.clock, perf_counter=time.perf_counter)
        self._state = SimpleNamespace(
            agents={"patterns": True, "telegram": False, "zones": False, "auto": case.auto},
            **{"close_at_all": {}, "trade_lock": asyncio.Lock(), "telegram": None, "zones_agent": None},
            **{"auto_agent": None, "patterns_agent": None, "tg_profile_at": math.inf},
            **{"zones_since": self.clock(), "auto_since": self.clock()},
            odds=modules["trade_odds"].OddsLog(folder / "probabilidades.json"),
            tg_book=SimpleNamespace(open_tickets=set, open_trades=list),
        )
        self._server: dict[str, Any] = {
            **modules,
            **{"asyncio": asyncio, "time": self._time, "log": _StrictLog("original"), "Literal": Literal},
            **{"BaseModel": BaseModel, "HTTPException": _HTTPError, "mt5_client": _client(self.broker)},
            **{"mt5_call": _mt5_call, "SignalBook": self._book_module.SignalBook, "BACKTEST_EVERY": 0},
            "app": SimpleNamespace(state=self._state, put=_route, post=_route),
            **{name: lambda: None for name in ("save_agents", "publish_telegram", "publish_patterns", "publish_auto")},
        }
        exec(compile(source, "server.py", "exec"), self._server)
        history = modules["signal_history"].SignalHistoryCSV(folder / "historial.csv")
        book = self._book_module.SignalBook(
            *(path, history, GOLD.point, GOLD.digits, GOLD.contract_size, TIMEFRAME_SECONDS, "XAUUSD", ""),
            *(GOLD.volume_min, GOLD.volume_step),
        )
        self._market = self._server["Market"]("XAUUSD", GOLD, book, 0.03, True)
        self._market.backtest_at = math.inf
        self._state.markets, self._state.main = {"XAUUSD": self._market}, self._market
        self.set_lot(0.03)

    async def _call(self, name: str, *args: Any) -> Any:
        with patch.object(self._book_module, "time", self._time):
            return await self._server[name](*args)

    async def cycle(self) -> Any:
        await self._call("scan_market", self._market)
        return [[p["ticket"], p["prob_live"]] for p in self._market.positions or []]

    async def accept(self, signal_id: str) -> None:
        await self._call("signal_action", signal_id, "accept")

    async def close(self, signal_id: str) -> None:
        await self._call("signal_action", signal_id, "close")

    async def decide(self, signal_id: str, action: str) -> None:
        await self._call("signal_action", signal_id, action)

    async def close_at(self, signal_id: str, tp: int | None) -> None:
        await self._call("signal_close_at", signal_id, SimpleNamespace(tp=tp))

    async def close_at_all(self, tp: int | None) -> Any:
        return (await self._call("put_close_at_all", SimpleNamespace(tp=tp)))["errors"]

    async def close_external(self, ticket: int) -> None:
        await self._call("close_external_position", ticket)

    async def close_group(self, which: str) -> Any:
        result = await self._call("close_trades", SimpleNamespace(which=which))
        return [result[key] for key in ("closed", "pnl", "gone", "errors")]

    async def set_agent(self, name: str, enabled: bool) -> None:
        await self._call("put_agent", name, SimpleNamespace(enabled=enabled))

    def set_lot(self, lot: float) -> None:
        self._market.lot = lot
        self._market.book.set_lot(lot)

    def set_verdicts(self, verdicts: dict[tuple[str, str], str] | None) -> None:
        self._market.backtest = verdicts and {
            f"{setup} {tf}": cases.backtest_result(verdict) for (setup, tf), verdict in verdicts.items()
        }

    def stored(self) -> list[dict[str, Any]]:
        return [dict(signal) for signal in self._market.book._signals.values()]

    def views(self) -> dict[str, Any]:
        market = self._market
        return {
            "zonas listas": self._state.zones_agent["ready"],
            "zonas vigentes": self._state.zones_agent["count"],
            "zonas": {tf: view["zones"] for tf, view in market.zones_views.items()},
            "esperan": market.watch_view["items"],
            "tendencias": market.watch_view["trends"],
            "niveles": market.levels_view["timeframes"],
            "visibles": [signal["id"] for signal in market.book.public()],
        }


async def play(desk: cases.Desk, case: cases.Case) -> list[dict[str, Any]]:
    recorder = cases.Recorder(desk)
    await case.play(recorder)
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
            for number, (name, case) in enumerate((cases.CASES | cases.FIXED).items()):
                folder = Path(temporary) / str(number)
                folder.mkdir()
                results[name] = asyncio.run(play(OriginalDesk(modules, source, folder, case), case))
    output.mkdir(parents=True, exist_ok=True)
    reference.save(NAME, {"commit": COMMIT, "cases": results}, output)


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera la referencia de los servicios con el código original.")
    parser.add_argument("repository", type=Path, help="carpeta del repositorio original")
    parser.add_argument("--output", type=Path, default=cases.REFERENCES_DIR)
    arguments = parser.parse_args()
    generate(arguments.repository, arguments.output)
    size = (arguments.output / f"{NAME}.json").stat().st_size
    sys.stdout.write(f"{len(cases.CASES | cases.FIXED)} situaciones, {size / 1024:.1f} KB\n")


if __name__ == "__main__":
    main()
