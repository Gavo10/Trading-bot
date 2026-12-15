"""Genera la referencia del contrato: qué responde el `server.py` original a cada petición de la página y por `/ws`.

Uso, desde `backend/`: python -m tests.characterization.generate_contract_reference <repositorio original>

Como los demás generadores, extrae el commit fijado a una carpeta temporal, toma de `server.py` solo SERVER_NAMES, con
sus rutas, y sustituye MetaTrader por el broker falso. No abre ningún puerto, no lee el `.env` ni conecta con Telegram.
"""

import argparse
import ast
import asyncio
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any, Literal
from unittest.mock import patch

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from app.domain.models import CHART_TIMEFRAMES
from app.repositories.broker.errors import BrokerConnectionError
from tests.characterization import contract_cases as cases
from tests.characterization import generate_page_reference as page
from tests.characterization import generate_services_reference as services
from tests.characterization import reference
from tests.characterization.generate_reference import COMMIT, extract
from tests.fakes.web import PageSocket, browser

NAME = "contract"
SERVER_NAMES = {
    *page.SERVER_NAMES,
    *services.SERVER_NAMES,
    *("DASHBOARD_VERSION", "ACCOUNT_INTERVAL", "HISTORY_BARS", "DEFAULT_TIMEFRAME", "LotIn", "_lot_payload"),
    *("get_lot", "put_lot", "daily_refresh", "publish_patterns", "publish_auto"),
    *("stream", "_send_history", "_stream"),
}


class OriginalContract(page.OriginalPage):
    def __init__(self, modules: dict[str, ModuleType], source: ast.Module, folder: Path) -> None:
        self._app = FastAPI()
        self._socket: PageSocket | None = None
        self._is_lost = False
        super().__init__(modules, source, folder)
        self._agents |= {"patterns": True, "zones": False, "auto": False}
        self._state.__dict__.update(
            **{"close_at_all": {}, "zones_agent": None, "auto_agent": None, "patterns_agent": None},
            **{"zones_since": self.clock(), "auto_since": self.clock()},
        )
        for market in self._state.markets.values():
            market.book.set_lot(0.03)
        self._publish("patterns", "auto", "zones", "backtest", "telegram")

    def _publish(self, *agents: str) -> None:
        for name in agents:
            self._server[f"publish_{name}"]()
        for market in self._state.markets.values():
            self._server["publish_watch"](market)
            self._server["publish_levels"](market)

    def _replacements(self) -> dict[str, Any]:
        self._app.state = self._state  # type: ignore[assignment]
        client = page._page_client(self.broker)
        bar_readers = ("get_bars", "get_bars_before", "get_bars_range")
        client.__dict__.update({name: _without_volume(getattr(client, name)) for name in bar_readers})
        client.get_trade_history = _with_orders(client.get_trade_history)
        client.terminal_status, client.reconnect = self._terminal_status, self._reconnect
        client.TIMEFRAMES = CHART_TIMEFRAMES
        self._state.tg_agent.info = lambda: {"status": "connected", "message": "Conectado", "channels": ["PULSE"]}
        return {
            **{"app": self._app, "HTTPException": HTTPException, "asyncio": asyncio, "mt5_client": client},
            **{"WebSocket": WebSocket, "WebSocketDisconnect": WebSocketDisconnect, "Literal": Literal},
            **{"LOT_FILE": self._folder / "ajustes.json", "save_agents": lambda: None},
            **{"RECONNECT_DELAY": 0.05, "POLL_INTERVAL": 0.01},
        }

    async def _terminal_status(self) -> tuple[bool, bool]:
        """Como en MetaTrader, tras perder la conexión no responde hasta que se vuelve a conectar."""
        status = await self.broker.terminal_status()
        self._is_lost |= not status.responds
        return not self._is_lost, status.connected and not self._is_lost

    async def _reconnect(self, _: object) -> bool:
        self._is_lost = not self.broker.responds
        return self.broker.responds

    async def request(
        self, method: str, path: str, body: Any = None, headers: Mapping[str, str] | None = None
    ) -> tuple[int, Any]:
        async with browser(self._app, headers) as client:
            response = await client.request(method, path, json=body)
        return response.status_code, response.json()

    async def open_socket(self, query: str) -> None:
        self._socket = await PageSocket(self._app, query).__aenter__()

    async def messages(self) -> list[dict[str, Any]]:
        assert self._socket is not None
        found = await self._socket.waiting(0.2 if self.broker.responds else 0.03)
        lost = [message for message in found if message["type"] == "status"]  # lo repite en cada intento de conectar
        return [message for message in found if message not in lost] if self.broker.responds else lost[:1]

    async def play(self, name: str) -> list[dict[str, Any]]:
        books = self._modules["signal_book"], self._modules["telegram_book"]
        with patch.object(books[0], "time", self._time), patch.object(books[1], "time", self._time):
            steps = await play(self, name)
            if self._socket:
                self._socket.task.cancel()  # el original solo ve que la página se fue cuando le envía algo
        return steps

    def set_analysis(self) -> None:
        market, state, found = self._state.main, self._state, cases.ANALYSIS
        market.book.watch, market.book.trend = found["watch"], found["trends"]
        market.book.levels, market.chart_zones = found["levels"], found["chart_zones"]
        market.backtest = {"rsi M15": cases.STRATEGY}
        state.tg_backtest, state.tg_profile = {"PULSE": cases.STRATEGY}, cases.PROFILE
        state.fib_study = {"timeframes": {"M15": cases.STUDY}, "computed_at": 5}
        self._publish("zones", "backtest", "telegram")


def _without_volume(read: Any) -> Any:
    """`mt5_client` solo da el volumen y el spread si se le piden, y para la página no se piden. Sin conexión no da
    ninguna vela."""

    async def bars(*args: Any) -> list[dict[str, Any]]:
        try:
            found = await read(*args)
        except BrokerConnectionError:
            return []
        return [{k: v for k, v in bar.items() if k not in ("volume", "spread")} for bar in found]

    return bars


def _with_orders(read: Any) -> Any:
    """`mt5_client` escribe el lado del historial como buy y sell."""

    async def history() -> list[dict[str, Any]] | None:
        rows: list[dict[str, Any]] | None = await read()
        return rows and [
            {k: v for k, v in row.items() if k != "is_open"} | {"side": "buy" if row["side"] == "long" else "sell"}
            for row in rows
        ]

    return history


async def play(desk: cases.ContractDesk, name: str) -> list[dict[str, Any]]:
    recorder = cases.ContractRecorder(desk)
    await (cases.CASES | cases.FIXED)[name](recorder)
    return recorder.steps


def generate(repository: Path, output: Path) -> None:
    results = {}
    with tempfile.TemporaryDirectory(prefix="tradebot-original-") as temporary:
        directory = Path(temporary) / "original"
        directory.mkdir()
        extract(repository, directory)
        source = ast.parse((directory / "server.py").read_text(encoding="utf-8"))
        source.body = [node for node in source.body if services._defined_name(node) in SERVER_NAMES]
        if missing := SERVER_NAMES - {services._defined_name(node) for node in source.body}:
            raise RuntimeError(f"No están en server.py: {', '.join(map(str, missing))}")
        with page._original(directory) as modules:
            for number, name in enumerate(cases.CASES | cases.FIXED):
                folder = Path(temporary) / str(number)
                folder.mkdir()
                results[name] = asyncio.run(OriginalContract(modules, source, folder).play(name))
    output.mkdir(parents=True, exist_ok=True)
    reference.save(NAME, {"commit": COMMIT, "cases": results}, output)


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera la referencia de lo que recibe la página.")
    parser.add_argument("repository", type=Path, help="carpeta del repositorio original")
    parser.add_argument("--output", type=Path, default=cases.REFERENCES_DIR)
    arguments = parser.parse_args()
    generate(arguments.repository, arguments.output)
    size = (arguments.output / f"{NAME}.json").stat().st_size
    sys.stdout.write(f"{len(cases.CASES | cases.FIXED)} situaciones, {size / 1024:.1f} KB\n")


if __name__ == "__main__":
    main()
