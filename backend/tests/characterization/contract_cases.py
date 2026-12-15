"""Lo que recibe la página del `server.py` original y de la API nueva en las mismas situaciones: rutas y `/ws`.

`ContractDesk` es lo que se puede hacer: el original lo implementa `generate_contract_reference` y el nuevo,
`test_contract_parity`. Todos los datos son inventados.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Protocol

from app.domain.broker import DayResult
from app.repositories.broker.errors import OrderOutcomeUnknownError, OrderRejectedError
from tests.characterization.page_cases import (
    BUY,
    CHAT,
    MAIN,
    NOTICE,
    OTHER,
    PULSE,
    REJECTED,
    SELL,
    _other,
    _set_series,
    account_trade,
    key,
)
from tests.characterization.service_cases import NOW, Clock, signal, zone_signal
from tests.fakes.broker import FakeBroker, Reply

REFERENCES_DIR = Path(__file__).parent / "contract_references"
FOREIGN = {"host": "web-ajena.example", "origin": "http://web-ajena.example"}
ID, SECOND = signal(1)["id"], signal(2)["id"]
LOST = OrderOutcomeUnknownError("MetaTrader no respondió a tiempo.")

WATCH = {"agent": "patterns", "setup": "rsi", "name": "RSI", "tf": "M15", "side": "long", "wait": True}
TREND = {"dir": 1, "bars": 7, "fast": 2651.5, "slow": 2650.25, "slow_before": 2650.0, "text": "Alcista"}
ZONE = {"tf": "H1", "kind": "ob", "side": "long", "bottom": 2640.0, "top": 2645.5, "start": int(NOW) - 7200}
FIBONACCI: dict[str, Any] = {
    **{"dir": 1, "b_confirmed": False, "atr": 3.2, "now": 0.1},
    **{"a": {"time": 1774000000, "price": 2600.0}, "b": {"time": 1774090000, "price": 2660.0}},
    "levels": [{"kind": "edge", "ratio": 0.0, "price": 2660.0}, {"kind": "retracement", "ratio": 0.5, "price": 2630.0}],
}
STRATEGY = {
    **{"setup": "rsi", "tf": "M15", "name": "RSI", "days": 90, "tp1": 0.5, "avg": 0.31, "win": 0.5},
    **{"p5": 1.0, "p50": 12.0, "p95": 25.0, "dd95": 8.0, "verdict": "rentable"},
    **{"trades": 40, "total": 12.5, "halves": [5.0, 7.5], "p_profit": 0.97, "p_random": None},
}
PROFILE = {
    **{"signals": 30, "matched": 20, "tp1_rate": 0.7, "tp1_known": 18, "random_tp1_rate": 0.5, "from": 1, "to": 2},
    "traits": [{"key": "rsi", "name": "RSI bajo", "telegram": 0.5, "random": 0.2, "z": 2.5}],
    "style": [{"key": "rsi", "name": "RSI bajo", "more": True, "telegram": 0.5, "random": 0.2}],
}
TARGET = {"ratio": 0.0, "hit": 0.5, "avg_r": 0.1, "break_even": 0.5}
STUDY = {
    **{"tf": "M15", "bars": 900, "from": 1, "to": 2, "impulses": 12},
    "rows": [{"ratio": 0.5, "fib": True, "trades": 4, "targets": [TARGET]}],
}
ANALYSIS: dict[str, Any] = {
    "watch": {"M15": [WATCH | {"level": 2648.5, "text": "cierre < 2648.5", "short": "RSI"}]},
    "trends": {"M15": TREND, "H4": TREND},
    "levels": {"M15": {"sr": [{"role": "support", "price": 2640.0, "touches": 3, "last": 5}], "fib": FIBONACCI}},
    "chart_zones": {"M15": [ZONE | {"id": "z1", "end": None}]},
}


class ContractDesk(Protocol):
    broker: FakeBroker
    clock: Clock

    async def request(
        self, method: str, path: str, body: Any = None, headers: Mapping[str, str] | None = None
    ) -> tuple[int, Any]: ...
    async def open_socket(self, query: str) -> None: ...
    async def messages(self) -> list[dict[str, Any]]:
        """Los que han llegado a la página desde la última vez."""

    async def message(self, msg_id: int, text: str, *, age: float, channel: str, chat: int) -> Any: ...
    def set_signals(self, symbol: str, signals: list[dict[str, Any]]) -> None: ...
    def record_odds(self, ticket: int, probability: float, basis: Any) -> None: ...
    def set_analysis(self) -> None:
        """Lo que calculan los bucles de fondo: ANALYSIS, STRATEGY, PROFILE y STUDY."""


class ContractRecorder:
    def __init__(self, desk: ContractDesk) -> None:
        self.desk, self.broker, self.clock = desk, desk.broker, desk.clock
        self.steps: list[dict[str, Any]] = []
        self._orders = 0

    async def ask(self, method: str, path: str, body: Any = None, headers: Mapping[str, str] | None = None) -> None:
        status, answer = await self.desk.request(method, path, body, headers)
        name = f"{method} {path}{f' {body}' if body is not None else ''}"
        self._add({"step": name, "status": status, "body": comparable(answer)})

    async def listen(self, name: str) -> None:
        self._add({"step": name, "messages": [comparable(message) for message in _merged(await self.desk.messages())]})

    def _add(self, step: dict[str, Any]) -> None:
        orders, self._orders = self.broker.orders[self._orders :], len(self.broker.orders)
        self.steps.append(step | ({"orders": orders} if orders else {}))

    async def telegram(self, msg_id: int, text: str) -> None:
        await self.desk.message(msg_id, text, age=5, channel=PULSE, chat=CHAT)


def _merged(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Los cambios seguidos, juntos: en cuántos mensajes llegan depende de cuándo se lee."""
    found: list[dict[str, Any]] = []
    for message in messages:
        if found and message["type"] == found[-1]["type"] == "update":
            found[-1] = found[-1] | message
        else:
            found.append(message)
    return found


def comparable(value: Any) -> Any:
    """Para JavaScript, 1 y 1.0 son el mismo número. El aviso del Excel lleva la hora y los nombres de los archivos. De
    los errores de validación de FastAPI solo importa que sean una lista."""
    if isinstance(value, dict):
        if value.keys() == {"ok", "message"}:
            return {"ok": value["ok"], "message": bool(value["message"])}
        return {name: comparable(item) for name, item in value.items()}
    if isinstance(value, list):
        is_validation = bool(value) and isinstance(value[0], dict) and "loc" in value[0]
        return "validación" if is_validation else [comparable(item) for item in value]
    return int(value) if isinstance(value, float) and value.is_integer() else value


type Play = Callable[[ContractRecorder], Awaitable[None]]


async def _lots(r: ContractRecorder) -> None:
    for symbol in ("", "?symbol=EURUSD", "?symbol=eurusd", "?symbol=GBPUSD"):
        await r.ask("GET", f"/api/lot{symbol}")
    await r.ask("PUT", "/api/lot", {"lot": 0.054})
    await r.ask("PUT", "/api/lot?symbol=EURUSD", {"lot": 1})
    for wrong in (0.001, 500, "mucho", None):
        await r.ask("PUT", "/api/lot", {"lot": wrong})
    await r.ask("PUT", "/api/lot", {})
    await r.ask("PUT", "/api/lot?symbol=GBPUSD", {"lot": 1})
    await r.ask("GET", "/api/lot")


async def _signals(r: ContractRecorder) -> None:
    sell, zone = signal(2, "short"), zone_signal(3)
    missed, simple = signal(4, status="missed", note="aviso"), signal(5, tps=None, tp1=None)
    r.desk.set_signals(MAIN, [signal(1), sell, zone, missed, simple])
    for path in (f"{ID}/accept", f"{ID}/accept", f"{ID}/reject", "no-existe/accept", f"{ID}/vender"):
        await r.ask("POST", f"/api/signals/{path}")
    await r.ask("POST", f"/api/signals/{ID}/accept?symbol=EURUSD")
    for tp in (9, 2, None):
        await r.ask("PUT", f"/api/signals/{ID}/close-at", {"tp": tp})
    await r.ask("PUT", f"/api/signals/{zone['id']}/close-at", {"tp": 1})
    await r.ask("PUT", "/api/signals/no-existe/close-at", {"tp": 1})
    await r.ask("POST", f"/api/signals/{ID}/dismiss")
    await r.ask("POST", f"/api/signals/{ID}/close")
    await r.ask("POST", f"/api/signals/{ID}/close")
    await r.ask("POST", f"/api/signals/{sell['id']}/reject")
    await r.ask("POST", f"/api/signals/{missed['id']}/decline")
    r.broker.replies = [Reply(OrderRejectedError(REJECTED))]
    await r.ask("POST", f"/api/signals/{zone['id']}/accept")


async def _close_at_all(r: ContractRecorder) -> None:
    r.desk.set_signals(MAIN, [signal(1), signal(2)])
    await r.ask("POST", f"/api/signals/{ID}/accept")
    await r.ask("POST", f"/api/signals/{SECOND}/accept")
    r.broker.replies = [Reply(OrderRejectedError(REJECTED))]
    await r.ask("PUT", "/api/close-at-all", {"tp": 1})
    await r.ask("PUT", "/api/close-at-all?symbol=EURUSD", {"tp": 3})
    for tp in (None, 4, "uno"):
        await r.ask("PUT", "/api/close-at-all", {"tp": tp})


async def _telegram(r: ContractRecorder) -> None:
    await r.telegram(1, BUY)
    await r.telegram(2, SELL)
    await r.telegram(3, NOTICE)
    for tp in (2, 7, None):
        await r.ask("PUT", f"/api/telegram/{key(1)}/close-at", {"tp": tp})
    await r.ask("POST", f"/api/telegram/{key(1)}/close")
    await r.ask("POST", f"/api/telegram/{key(1)}/close")
    await r.ask("PUT", f"/api/telegram/{key(9)}/close-at", {"tp": 1})
    await r.ask("POST", f"/api/telegram/{key(9)}/close")
    r.broker.replies = [Reply(OrderRejectedError(REJECTED))]
    await r.ask("POST", f"/api/telegram/{key(2)}/close")


async def _positions(r: ContractRecorder) -> None:
    r.broker.add_external(901, time=3)
    r.broker.add_external(902, "short", profit=-4.5, time=2)
    r.broker.add_external(903, profit=2.0, time=1)
    for ticket in ("901", "901", "uno"):
        await r.ask("POST", f"/api/positions/{ticket}/close")
    r.broker.replies = [Reply(OrderRejectedError(REJECTED))]
    await r.ask("POST", "/api/positions/902/close")
    r.desk.set_signals(MAIN, [signal(1)])
    await r.ask("POST", f"/api/signals/{ID}/accept")
    await r.telegram(1, BUY)
    await r.ask("POST", "/api/close-trades", {"which": "profit"})
    r.broker.replies = [Reply(OrderRejectedError(REJECTED))]
    await r.ask("POST", "/api/close-trades", {"which": "all"})
    await r.ask("POST", "/api/close-trades", {"which": "algunas"})
    r.broker.responds = False
    await r.ask("POST", "/api/close-trades", {"which": "all"})
    await r.ask("POST", "/api/positions/902/close")


async def _agents(r: ContractRecorder) -> None:
    r.desk.set_signals(MAIN, [signal(1)])
    for name in ("patterns", "zones", "auto", "telegram"):
        for enabled in (False, True):
            await r.ask("PUT", f"/api/agents/{name}", {"enabled": enabled})
    await r.ask("PUT", "/api/agents/otro", {"enabled": True})
    await r.ask("PUT", "/api/agents/auto", {})


async def _history(r: ContractRecorder) -> None:
    executed: dict[str, Any] = {"status": "accepted", "ticket": 501, "prob_open": 0.61, "prob_target": 2}
    r.desk.set_signals(MAIN, [signal(1, prob_live=0.7, **executed)])
    r.desk.record_odds(502, 0.333, "distancias")
    is_open = {"is_open": True, "close_time": None, "exit": None, "closed_by": None, "sl_tp_from": "now"}
    r.broker.history = [
        account_trade(501, "agente pullback M15", opened_by="auto", magic=5, **is_open),
        account_trade(502, "agente ob H1>M15", side="short", opened_by="zones", closed_by="sl"),
        account_trade(503, "a mano", opened_by="mobile", closed_by="desktop", sl_tp_from="open"),
    ]
    await r.ask("GET", "/api/history")
    r.broker.responds = False
    await r.ask("GET", "/api/history")


async def _bars(r: ContractRecorder) -> None:
    _set_series(r.broker, m5=600)
    m15 = r.broker.series["M15"]
    r.clock.now = float(m15[-1].time)
    r.broker.now = replace(r.broker.now, time=m15[-1].time + 7200)
    await r.ask("GET", f"/api/bars?timeframe=M15&before={m15[50].time}&count=3")
    await r.ask("GET", f"/api/bars?timeframe=M15&before={m15[0].time}")
    await r.ask("GET", f"/api/bars?timeframe=M5&before={m15[50].time}")
    await r.ask("GET", "/api/bars?timeframe=M15")
    await r.ask("GET", "/api/bars?timeframe=M15&before=1&symbol=GBPUSD")
    start = m15[100].time
    trade = f"/api/trade-bars?symbol=XAUUSD%2B&start={start}"
    for rest in (f"&end={start + 600}&timeframe=M30", f"&end={start - 60}", f"&end={start + 600}&timeframe=D1"):
        await r.ask("GET", trade + rest)
    await r.ask("GET", f"/api/trade-bars?symbol=XAU%20USD&start={start}")
    await r.ask("GET", "/api/trade-bars?symbol=XAUUSD%2B")


async def _fibonacci(r: ContractRecorder) -> None:
    _set_series(r.broker, m5=120)
    await r.ask("GET", "/api/fibonacci")
    r.desk.set_analysis()
    await r.ask("GET", "/api/fibonacci?timeframe=M15")
    await r.ask("GET", "/api/fibonacci?timeframe=H4")


async def _daily(r: ContractRecorder) -> None:
    await r.ask("POST", "/api/daily/refresh")
    day = [DayResult("2026-01-14", 12.5, 2)]
    r.broker.daily = {"all": day, "mobile": [], "telegram": day}
    await r.ask("POST", "/api/daily/refresh")


async def _socket(r: ContractRecorder) -> None:
    """Todo lo que puede llegar a una página, y lo que llega al cambiar algo."""
    _set_series(r.broker, m5=120)
    r.broker.daily = {"all": [DayResult("2026-01-14", 12.5, 2)], "mobile": [], "telegram": []}
    await r.ask("POST", "/api/daily/refresh")
    r.broker.add_external(901)
    await r.ask("POST", "/api/positions/1/close")  # lee las posiciones de fuera
    r.desk.set_signals(MAIN, [signal(1), zone_signal(2)])
    await r.telegram(1, BUY)
    r.desk.set_analysis()
    await r.desk.open_socket("timeframe=M15&symbol=xauusd")
    await r.listen("al abrir la página")
    await r.listen("sin cambios")
    last = r.broker.series["M15"][-1]
    r.broker.series["M15"][-1] = replace(last, close=last.close + 1, high=last.high + 5)
    await r.listen("se mueve la vela")
    await r.ask("PUT", "/api/agents/auto", {"enabled": True})
    await r.listen("casilla marcada")
    await r.ask("PUT", "/api/close-at-all", {"tp": 2})
    await r.listen("botón TP2")
    await r.ask("POST", f"/api/signals/{ID}/reject")
    await r.listen("señal rechazada")
    r.desk.set_signals(OTHER, [_other(3)])
    await r.listen("aviso de otro símbolo")
    r.broker.responds = False
    await r.listen("sin conexión")
    r.broker.responds = True
    await r.listen("conexión recuperada")


async def _socket_defaults(r: ContractRecorder) -> None:
    _set_series(r.broker, m5=40)
    await r.desk.open_socket("timeframe=M5&symbol=GBPUSD")
    await r.listen("símbolo y temporalidad desconocidos")


async def _socket_of_other_symbol(r: ContractRecorder) -> None:
    _set_series(r.broker, m5=40)
    await r.desk.open_socket("symbol=EURUSD")
    await r.listen("al abrir")
    await r.telegram(1, BUY)
    await r.listen("aviso de Telegram")


CASES: dict[str, Play] = {
    "lotaje": _lots,
    "señales": _signals,
    "cerrar todo en": _close_at_all,
    "telegram": _telegram,
    "posiciones": _positions,
    "agentes": _agents,
    "historial": _history,
    "velas": _bars,
    "fibonacci": _fibonacci,
    "resultado por día": _daily,
    "datos en vivo": _socket,
    "datos en vivo por defecto": _socket_defaults,
    "datos en vivo de otro símbolo": _socket_of_other_symbol,
}


# ---------- Corregido ----------


async def _foreign_page(r: ContractRecorder) -> None:
    """Otra web abierta en el navegador acepta una señal y lee datos."""
    r.desk.set_signals(MAIN, [signal(1)])
    await r.ask("POST", f"/api/signals/{ID}/accept", headers=FOREIGN)
    await r.ask("GET", "/api/lot", headers=FOREIGN)


async def _unknown_outcome(r: ContractRecorder) -> None:
    r.desk.set_signals(MAIN, [signal(1)])
    r.broker.replies = [Reply(LOST, executes=True)]
    await r.ask("POST", f"/api/signals/{ID}/accept")


FIXED: dict[str, Play] = {"petición de otra web": _foreign_page, "resultado desconocido": _unknown_outcome}
