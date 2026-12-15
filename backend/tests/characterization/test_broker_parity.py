"""El adaptador de MetaTrader envía y devuelve lo mismo que el original (ver `generate_broker_reference`)."""

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

import pytest
from pydantic import SecretStr

from app.domain.broker import AccountTrade, OpenStatus, PositionStatus
from app.domain.models import Bar
from app.repositories.broker import mt5_account
from app.repositories.broker.mt5_account import MAGICS
from app.repositories.broker.mt5_market import Mt5Config
from app.repositories.broker.mt5_orders import Mt5Orders
from tests.characterization import broker_cases, reference
from tests.characterization.broker_cases import CASES, FixedDatetime

REFERENCES: dict[str, Any] = reference.load("broker", broker_cases.REFERENCES_DIR)["cases"]
ERRORS = {"BrokerConnectionError": "MT5Error", "OrderRejectedError": "TradeError"}
OPENERS = {magic: opener for opener, magic in MAGICS.items()}

# Donde el original daba la orden por rechazada y ahora se dice que no se sabe si entró.
UNKNOWN = {
    f"{operation}: {reply}"
    for operation in ("abrir", "modificar", "cerrar")
    for reply in (
        *(f"respuesta {code}" for code in (10005, 10010, 10011, 10012, 10023, 10028, 10031, 10037, 10047)),
        *(f"sin respuesta {code}" for code in (-1, -10001, -10002, -10004, -10005)),
    )
}


def config_of(case: broker_cases.Case) -> Mt5Config:
    values = {**broker_cases.SETTINGS, **case.settings}
    return Mt5Config(
        symbol=values["symbol"],
        symbols=values["symbols"],
        trading=True,
        path=values["mt5_path"],
        login=values["login"],
        password=SecretStr(values["password"]) if values["password"] else None,
        server=values["server"],
    )


def original_calls(broker: Mt5Orders) -> dict[str, Callable[..., Any]]:
    """Las funciones del original, con sus argumentos y sus diccionarios, sobre el adaptador nuevo."""

    def optional(convert: Callable[[Any], Any], value: Any) -> Any:
        return None if value is None else convert(value)

    def start() -> dict[str, Any]:
        specs = {key: asdict(spec) for key, spec in broker.connect().items()}
        for spec in specs.values():
            del spec["stops_level"]  # el original lo leía al abrir
        return specs

    def bars(found: list[Bar], spread: bool = False, volume: bool = False) -> list[dict[str, Any]]:
        hidden = {name for name, shown in (("spread", spread), ("volume", volume)) if not shown}
        return [{key: value for key, value in asdict(bar).items() if key not in hidden} for bar in found]

    def status(value: PositionStatus) -> dict[str, Any]:
        return {"open": isinstance(value, OpenStatus), **asdict(value)}

    def trade(value: AccountTrade) -> dict[str, Any]:
        row = asdict(value)
        row["open"] = row.pop("is_open")
        return {**row, "side": "buy" if value.side == "long" else "sell"}

    def open_position(*args: Any) -> dict[str, Any]:
        symbol, side, lot, sl_distance, tp_distance, comment, magic = args
        return asdict(broker.open_by_distance(symbol, side, lot, sl_distance, tp_distance, comment, OPENERS[magic]))

    return {
        "start": start,
        "reconnect": broker.reconnect,
        "terminal_status": lambda: tuple(asdict(broker.terminal_status()).values()),
        "max_chart_bars": broker.max_bars,
        "get_account": lambda: optional(asdict, broker.account()),
        "get_quote": lambda symbol: optional(lambda quote: (quote.bid, quote.ask), broker.quote(symbol)),
        "server_time": lambda symbol: optional(lambda quote: quote.time, broker.quote(symbol)),
        "get_bars": lambda symbol, tf, count, *extra: bars(broker.bars(symbol, tf, count), *extra),
        "get_bars_before": lambda *args: bars(broker.bars_before(*args)),
        "get_bars_range": lambda *args: bars(broker.bars_range(*args)),
        "get_history": lambda symbol, tf, want, *extra: bars(broker.bars_history(symbol, tf, want), *extra),
        "get_positions": lambda symbol: optional(lambda found: list(map(asdict, found)), broker.positions(symbol)),
        "position_status": lambda ticket: optional(status, broker.position_status(ticket)),
        "get_trade_history": lambda: optional(lambda found: list(map(trade, found)), broker.trade_history()),
        "get_account_daily_results": broker.daily_results,
        "open_position": open_position,
        "open_position_at": lambda *args: asdict(broker.open_at_levels(*args)),
        "modify_position": broker.modify_position,
        "close_position": broker.close_position,
    }


def simplified(value: Any) -> Any:
    """Sin el `magic` de las posiciones abiertas, que nadie usa, y con los niveles vacíos como decimales, no como 0."""
    if isinstance(value, list):
        return [simplified(item) for item in value]
    if not isinstance(value, dict):
        return value
    if "opened_by" in value:
        if "close_time" not in value:
            value = {key: item for key, item in value.items() if key != "magic"}
        value |= {key: float(value[key]) for key in ("sl", "tp", "sl_open", "tp_open")}
    return {key: simplified(item) for key, item in value.items()}


def test_every_case_has_a_reference() -> None:
    assert REFERENCES.keys() == CASES.keys()
    assert CASES.keys() > UNKNOWN


@pytest.mark.parametrize("name", CASES)
def test_same_requests_and_results(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mt5_account, "datetime", FixedDatetime)
    case = CASES[name]
    fake = broker_cases.build_fake(case)
    calls = original_calls(Mt5Orders(fake, config_of(case)))

    result = broker_cases.record(lambda call, args: calls[call](*args), fake, case)

    expected = {**REFERENCES[name], "results": simplified(REFERENCES[name]["results"])}
    for _, value in result["results"]:
        if isinstance(value, dict) and "error" in value:
            value["error"] = ERRORS.get(value["error"], value["error"])
    if name in UNKNOWN:
        [[_, old]] = expected["results"]
        [[_, new]] = result["results"]
        assert old["error"] == "TradeError"
        assert new["error"] == "OrderOutcomeUnknownError"
        assert old["text"].split(": ", 1)[1].rstrip(".") in new["text"]
        del expected["results"], result["results"]
    assert reference.differences(expected, result) == []
