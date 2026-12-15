"""Librería MetaTrader5 falsa: mismas funciones y constantes que usa el adaptador, con una cuenta inventada en memoria.

Las órdenes se ejecutan al precio del tick. `replies` hace fallar a propósito las siguientes llamadas a `order_send`.
"""

import os
import pickle
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

SERVER_NOW = 1768399200  # 14 de enero de 2026, 14:00 en el reloj del servidor
DISCONNECTED = (-10004, "No IPC connection")


@dataclass
class Reply:
    """Respuesta de `order_send`. `executes`: si la orden entra; `error`: no devuelve nada y deja ese error; `dies`: el
    proceso muere sin responder."""

    retcode: int = 10009
    comment: str = "Request executed"
    executes: bool = False
    error: tuple[int, str] | None = None
    dies: bool = False


class FakeMetaTrader:
    TIMEFRAMES: ClassVar = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 16385, "H4": 16388}
    TIMEFRAME_M1, TIMEFRAME_M5, TIMEFRAME_M15, TIMEFRAME_M30, TIMEFRAME_H1, TIMEFRAME_H4 = TIMEFRAMES.values()
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_CONTEST, ACCOUNT_TRADE_MODE_REAL = range(3)
    ACCOUNT_MARGIN_MODE_RETAIL_NETTING, ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 0, 2
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = DEAL_TYPE_BUY, DEAL_TYPE_SELL = 0, 1
    POSITION_TYPE_BUY = 0
    DEAL_ENTRY_IN, DEAL_ENTRY_OUT, DEAL_ENTRY_INOUT, DEAL_ENTRY_OUT_BY = range(4)
    POSITION_REASON_CLIENT, POSITION_REASON_MOBILE, POSITION_REASON_WEB, POSITION_REASON_EXPERT = range(4)
    DEAL_REASON_CLIENT, DEAL_REASON_MOBILE, DEAL_REASON_WEB, DEAL_REASON_EXPERT = range(4)
    DEAL_REASON_SL, DEAL_REASON_TP, DEAL_REASON_SO = 4, 5, 6
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP = 1, 6
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = range(3)
    ORDER_TIME_GTC = 0
    TRADE_RETCODE_PLACED, TRADE_RETCODE_DONE, TRADE_RETCODE_NO_CHANGES = 10008, 10009, 10025

    def __init__(self) -> None:
        self.connected = True  # si el terminal responde
        self.error = (1, "Success")
        self.can_initialize = True
        self.can_select = True
        self.terminal = SimpleNamespace(connected=True, trade_allowed=True, maxbars=100_000)
        self.account: SimpleNamespace | None = SimpleNamespace(
            login=12345678,
            server="Inventado-Demo",
            trade_mode=self.ACCOUNT_TRADE_MODE_DEMO,
            balance=10_000.0,
            equity=10_012.5,
            currency="USD",
            trade_allowed=True,
            trade_expert=True,
            margin_mode=self.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING,
        )
        self.symbols = {
            "XAUUSD": _symbol("XAUUSD", digits=2, contract=100.0, stops_level=20),
            "EURUSD+": _symbol("EURUSD+", digits=5, contract=100_000.0, stops_level=0),
        }
        self.ticks: dict[str, SimpleNamespace] = {
            "XAUUSD": SimpleNamespace(bid=2650.1, ask=2650.35, time=SERVER_NOW),
            "EURUSD+": SimpleNamespace(bid=1.08451, ask=1.08463, time=SERVER_NOW),
        }
        self.bars: dict[tuple[str, int], list[dict[str, float]]] = {}
        self.positions: list[SimpleNamespace] = []
        self.deals: list[SimpleNamespace] = []
        self.orders: list[SimpleNamespace] = []
        self.next_ticket = 5000
        self.check: tuple[int, str] | None = (0, "Done")
        self.replies: list[Reply] = []
        self.sent: list[dict[str, Any]] = []
        self.checked: list[dict[str, Any]] = []
        self.initialized: list[dict[str, Any]] = []
        self.calls: list[str] = []
        # Para usarla desde otro proceso
        self.state_file: Path | None = None  # dónde guarda su estado tras cada cambio
        self.gate: Path | None = None  # las velas no llegan hasta que exista este archivo
        self.waiting: Path | None = None  # se crea al empezar a esperarlas

    # ---------- Conexión ----------

    def initialize(self, **options: Any) -> bool:
        self.initialized.append(options)
        self.connected = self.can_initialize
        self.error = (1, "Success") if self.connected else (-6, "Terminal: Authorization failed")
        self._called("initialize")
        return self.connected

    def shutdown(self) -> None:
        self._called("shutdown")

    def last_error(self) -> tuple[int, str]:
        return self.error if self.connected or self.error[0] != 1 else DISCONNECTED

    def terminal_info(self) -> SimpleNamespace | None:
        return self.terminal if self.connected else None

    def account_info(self) -> SimpleNamespace | None:
        return self.account if self.connected else None

    # ---------- Mercado ----------

    def symbol_info(self, name: str) -> SimpleNamespace | None:
        return self.symbols.get(name) if self.connected else None

    def symbols_get(self, pattern: str) -> list[SimpleNamespace]:
        return [info for name, info in self.symbols.items() if pattern.strip("*") in name]

    def symbol_select(self, name: str, enable: bool) -> bool:
        return self.can_select and enable and name in self.symbols

    def symbol_info_tick(self, name: str) -> SimpleNamespace | None:
        return self.ticks.get(name) if self.connected else None

    def copy_rates_from_pos(self, symbol: str, timeframe: int, start: int, count: int) -> list[Any] | None:
        self._called("copy_rates_from_pos")
        if self.waiting:
            self.waiting.touch()
        while self.gate and not self.gate.exists():
            time.sleep(0.005)
        bars = self.bars.get((symbol, timeframe), [])
        if not self.connected or 0 < self.terminal.maxbars <= count:
            return None
        return bars[max(0, len(bars) - start - count) : len(bars) - start]

    def copy_rates_from(self, symbol: str, timeframe: int, until: int, count: int) -> list[Any] | None:
        bars = [bar for bar in self.bars.get((symbol, timeframe), []) if bar["time"] <= until]
        return bars[-count:] if self.connected else None

    def copy_rates_range(self, symbol: str, timeframe: int, start: int, end: int) -> list[Any] | None:
        bars = self.bars.get((symbol, timeframe), [])
        return [bar for bar in bars if start <= bar["time"] <= end] if self.connected else None

    # ---------- Cuenta ----------

    def positions_get(self, symbol: str | None = None, ticket: int | None = None) -> list[SimpleNamespace] | None:
        if not self.connected:
            return None
        return [p for p in self.positions if symbol in (None, p.symbol) and ticket in (None, p.ticket)]

    def history_deals_get(
        self, *period: datetime, ticket: int | None = None, position: int | None = None
    ) -> list[SimpleNamespace] | None:
        if not self.connected:
            return None
        return [
            deal
            for deal in _within(self.deals, period)
            if ticket in (None, deal.order) and position in (None, deal.position_id)
        ]

    def history_orders_get(self, *period: datetime) -> list[SimpleNamespace] | None:
        return list(_within(self.orders, period)) if self.connected else None

    # ---------- Órdenes ----------

    def order_check(self, request: dict[str, Any]) -> SimpleNamespace | None:
        self.checked.append(dict(request))
        if self.check is None:
            self.error = (-2, "Invalid arguments")
            return None
        return SimpleNamespace(retcode=self.check[0], comment=self.check[1])

    def order_send(self, request: dict[str, Any]) -> SimpleNamespace | None:
        self.sent.append(dict(request))
        reply = self.replies.pop(0) if self.replies else Reply(executes=True)
        self.next_ticket += 1
        order = self.next_ticket if reply.executes else 0
        if reply.executes:
            self._execute(request, order)
        self._called("order_send")
        if reply.dies:
            os._exit(1)
        if reply.error:
            self.error = reply.error
            return None
        return SimpleNamespace(
            retcode=reply.retcode,
            comment=reply.comment,
            order=order,
            price=request.get("price", 0.0),
            volume=request.get("volume", 0.0),
        )

    def _execute(self, request: dict[str, Any], order: int) -> None:
        if request["action"] == self.TRADE_ACTION_SLTP:
            position = self._position(request["position"])
            position.sl, position.tp = request["sl"], request["tp"]
            return
        now = self.ticks[request["symbol"]].time
        details = {name: request[name] for name in ("symbol", "type", "volume", "magic", "comment")}
        details |= {"time": now, "reason": self.DEAL_REASON_EXPERT}
        if "position" in request:
            position = self._position(request["position"])
            position.volume = round(position.volume - request["volume"], 8)
            if position.volume <= 0:
                self.positions.remove(position)
            entry, position_id = self.DEAL_ENTRY_OUT, position.ticket
        else:
            levels = {"sl": request["sl"], "tp": request["tp"]}
            self.positions.append(make_position(order, **details, **levels, price_open=request["price"]))
            self.orders.append(SimpleNamespace(ticket=order, time=now, **levels))
            entry, position_id = self.DEAL_ENTRY_IN, order
        self.deals.append(make_deal(position_id, entry=entry, order=order, price=request["price"], **details))

    def _position(self, ticket: int) -> SimpleNamespace:
        return next(p for p in self.positions if p.ticket == ticket)

    # ---------- Estado entre procesos ----------

    def _called(self, name: str) -> None:
        self.calls.append(name)
        if self.state_file:
            self.state_file.write_bytes(pickle.dumps(self))


def _symbol(name: str, *, digits: int, contract: float, stops_level: int) -> SimpleNamespace:
    return SimpleNamespace(
        name=name,
        digits=digits,
        point=10.0**-digits,
        volume_min=0.01,
        volume_max=50.0,
        volume_step=0.01,
        trade_contract_size=contract,
        currency_profit="USD",
        trade_stops_level=stops_level,
        filling_mode=1,
    )


def _within(items: list[SimpleNamespace], period: tuple[datetime, ...]) -> Iterator[SimpleNamespace]:
    if not period:
        yield from items
        return
    start, end = (moment.timestamp() for moment in period)
    yield from (item for item in items if start <= item.time <= end)


def make_position(ticket: int, **values: Any) -> SimpleNamespace:
    defaults: dict[str, Any] = {
        **{"symbol": "XAUUSD", "type": 0, "volume": 0.03, "price_open": 2645.0, "sl": 2640.0, "tp": 2670.0},
        **{"profit": 15.3, "swap": -0.21, "time": SERVER_NOW - 3600, "magic": 0, "reason": 3, "comment": ""},
    }
    return SimpleNamespace(ticket=ticket, **{**defaults, **values})


def make_deal(position_id: int, **values: Any) -> SimpleNamespace:
    defaults: dict[str, Any] = {
        **{"symbol": "XAUUSD", "type": 0, "entry": 0, "order": position_id, "volume": 0.03, "price": 2645.0},
        **{"profit": 0.0, "commission": -0.09, "swap": 0.0, "fee": 0.0, "time": SERVER_NOW - 3600},
        **{"magic": 0, "reason": 3, "comment": ""},
    }
    merged = {**defaults, **values}
    return SimpleNamespace(position_id=position_id, time_msc=merged["time"] * 1000, **merged)
