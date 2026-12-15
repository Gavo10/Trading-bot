"""Situaciones con las que se compara el adaptador de MetaTrader con el `mt5_client.py` original. Todo es inventado.

Las llamadas usan los nombres y argumentos del original; `test_broker_parity` los traduce a los nuevos."""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from types import SimpleNamespace
from typing import Any, NamedTuple

from tests.fakes.metatrader import SERVER_NOW, FakeMetaTrader, Reply, make_deal, make_position

REFERENCES_DIR = Path(__file__).parent / "broker_references"
SETTINGS = {
    **{"mt5_path": None, "login": None, "password": None, "server": None},
    **{"symbol": "XAUUSD", "symbols": ("XAUUSD", "EURUSD", "BTCUSD")},
}
LOGIN = {"mt5_path": "C:/MT5/terminal64.exe", "login": 12345678, "password": "inventada", "server": "Inventado-Demo"}
RETCODES = range(10004, 10048)
TICKET = 900

Call = tuple[str, tuple[Any, ...]]


class FixedDatetime(datetime):
    """Reloj parado a las 12:00 UTC, dos horas por detrás del servidor."""

    @classmethod
    def now(cls, tz: tzinfo | None = None) -> "FixedDatetime":
        return cls(2026, 1, 14, 12, tzinfo=tz or UTC)


class Case(NamedTuple):
    """`prepare` deja la librería falsa en la situación que se prueba; `settings` cambia la configuración."""

    calls: list[Call]
    prepare: Callable[[FakeMetaTrader], None] = lambda _: None
    settings: dict[str, Any] = {}  # noqa: RUF012


def record(call: Callable[[str, tuple[Any, ...]], Any], fake: FakeMetaTrader, case: Case) -> dict[str, Any]:
    """Resultado o error de cada llamada y lo que recibió la librería."""
    results = []
    for name, args in case.calls:
        try:
            results.append([name, call(name, args)])
        except Exception as error:
            results.append([name, {"error": type(error).__name__, "text": str(error)}])
    received = {"initialize": fake.initialized, "check": fake.checked, "send": fake.sent, "calls": fake.calls}
    return {"results": results, **received}


def build_fake(case: Case) -> FakeMetaTrader:
    fake = FakeMetaTrader()
    for timeframe, (code, step) in {"M1": (1, 60), "M15": (15, 900), "H4": (16388, 14400)}.items():
        count = 1500 if timeframe == "M1" else 20
        first = SERVER_NOW - (count - 1) * step
        fake.bars["XAUUSD", code] = [_bar(first + n * step, n) for n in range(count)]
    case.prepare(fake)
    return fake


def _bar(time: int, n: int) -> dict[str, float]:
    price = 2650 + n % 7
    return {
        **{"time": time, "open": price, "high": price + 1.5, "low": price - 1.25, "close": price + 0.5},
        **{"tick_volume": 100 + n, "spread": 20 + n % 3, "real_volume": 0},
    }


# ---------- Situaciones ----------


def _set(**values: Any) -> Callable[[FakeMetaTrader], None]:
    """Cambia atributos de la librería falsa. Con doble guion bajo, los de dentro: terminal__trade_allowed=False."""

    def prepare(fake: FakeMetaTrader) -> None:
        for path, value in values.items():
            *parents, name = path.split("__")
            target: Any = fake
            for parent in parents:
                target = getattr(target, parent)
            setattr(target, name, value)

    return prepare


def _gold(**values: Any) -> Callable[[FakeMetaTrader], None]:
    return lambda fake: vars(fake.symbols["XAUUSD"]).update(values)


def _with_position(
    *, then: Callable[[FakeMetaTrader], None] = lambda _: None, **values: Any
) -> Callable[[FakeMetaTrader], None]:
    def prepare(fake: FakeMetaTrader) -> None:
        fake.positions = [make_position(TICKET, magic=26112025, **values)]
        then(fake)

    return prepare


def _reply(**values: Any) -> Callable[[FakeMetaTrader], None]:
    return _set(replies=[Reply(**values)])


def _other_ticket(fake: FakeMetaTrader) -> None:
    """La posición no tiene el ticket de la orden que la abrió."""
    fake.positions = [make_position(TICKET, price_open=2650.4)]
    fake.deals = [make_deal(TICKET, order=5001)]

    def order_send(request: dict[str, Any]) -> SimpleNamespace:
        fake.sent.append(dict(request))
        return SimpleNamespace(retcode=10009, comment="", order=5001, price=0.0, volume=0.0)

    fake.order_send = order_send  # type: ignore[method-assign]


def _lost_position(fake: FakeMetaTrader) -> None:
    """La orden se acepta, pero su posición aún no aparece."""
    fake.replies = [Reply(retcode=10008)]


def _history(fake: FakeMetaTrader) -> None:
    """Operaciones abiertas y cerradas de todas las formas posibles, en varios días."""
    day = 86400
    openers = ((26112025, 3), (26112026, 3), (26112027, 3), (26112029, 3), (0, 0), (0, 1), (0, 2), (777, 3))
    closers = ((0, 4), (0, 5), (0, 6), (26112025, 3), (0, 1), (0, 0), (777, 3), (26112026, 3))
    fake.deals = [make_deal(0, type=2, profit=10_000.0, commission=0.0, time=SERVER_NOW - 40 * day)]
    for n, ((magic, reason), (close_magic, close_reason)) in enumerate(zip(openers, closers, strict=True)):
        ticket, start, side = 100 + n, SERVER_NOW - n * day - 7200, n % 2
        fake.orders.append(SimpleNamespace(ticket=ticket, time=start, sl=2640.0 + n, tp=2670.0 + n))
        fake.deals.append(
            make_deal(ticket, type=side, time=start, magic=magic, reason=reason, comment=f"c{n}", symbol="XAUUSD")
        )
        exits = ((0.01, 2655.0, 10.0), (0.02, 2660.5, -31.13)) if n % 3 == 0 else ((0.03, 2651.0 + n, 4.21 * n),)
        for k, (volume, price, profit) in enumerate(exits):
            levels = {"sl": 2650.0, "tp": 2675.0} if n == 1 else {}
            fake.deals.append(
                make_deal(
                    ticket,
                    **{"type": 1 - side, "entry": (1, 2, 3)[n % 3], "order": 1000 + n, "volume": volume},
                    **{"price": price, "profit": profit, "swap": -0.07, "time": start + 600 * (k + 1)},
                    **{"magic": close_magic, "reason": close_reason},
                    **levels,
                )
            )
    # Abierta antes de los días pedidos y cerrada dentro; una sin cierre ni posición; y otra sin orden de apertura.
    fake.deals += [
        make_deal(200, time=SERVER_NOW - 30 * day, magic=26112026),
        make_deal(200, time=SERVER_NOW - day, type=1, entry=1, price=2649.0, profit=12.0, reason=5),
        make_deal(201, time=SERVER_NOW - 2 * day, symbol="EURUSD+", price=1.08),
        make_deal(202, time=SERVER_NOW - 3 * day, entry=1, type=1, profit=3.0, reason=1),
    ]
    fake.positions = [
        make_position(300, magic=26112027, comment="agente ob H1>M15"),
        make_position(301, type=1, reason=1, sl=0.0, tp=0.0),
    ]
    fake.deals += [make_deal(300), make_deal(300, type=1, entry=1, volume=0.01, profit=5.5), make_deal(301, type=1)]
    fake.orders.append(SimpleNamespace(ticket=300, time=SERVER_NOW - 3600, sl=2639.0, tp=2671.0))


def _origins(fake: FakeMetaTrader) -> None:
    fake.positions = [make_position(400 + n, type=n % 2, reason=n, swap=-0.004 * n) for n in range(5)]


def _open(**changes: Any) -> Call:
    values = {
        **{"symbol": "XAUUSD", "side": "long", "lot": 0.03, "sl": 5.126, "tp": 25.333},
        **{"comment": "bot pullback M15", "magic": 26112025, **changes},
    }
    return "open_position", tuple(values.values())


def _open_at(side: str, sl: float, tp: float, skip: float | None = None) -> Call:
    return "open_position_at", ("XAUUSD", side, 0.02, sl, tp, "TG GOLD SCALPER - IA un comentario largo", skip)


def _connection_cases() -> Iterator[tuple[str, Case]]:
    start: list[Call] = [("start", ())]
    yield "conectar", Case(start)
    yield "conectar con cuenta", Case(start, settings=LOGIN)
    yield "conectar con cuenta y sin contraseña", Case(start, settings={"login": 12345678})
    yield "no se puede conectar", Case(start, _set(can_initialize=False))
    yield "sin cuenta iniciada", Case(start, _set(account=None))
    yield "falta el símbolo principal", Case(start, settings={"symbol": "BTCUSD"})
    yield "no se activa el símbolo", Case(start, _set(can_select=False))
    yield "reconectar", Case([("reconnect", ())])
    yield "reconectar sin éxito", Case([("reconnect", ())], _set(can_initialize=False))
    reads: list[Call] = [
        ("terminal_status", ()),
        ("max_chart_bars", ()),
        ("get_account", ()),
        ("get_quote", ("XAUUSD",)),
        ("server_time", ("XAUUSD",)),
        ("get_positions", ("XAUUSD",)),
        ("position_status", (TICKET,)),
        ("get_trade_history", ()),
        ("get_account_daily_results", ("XAUUSD", 3)),
        ("get_bars", ("XAUUSD", "M15", 5, True, True)),
    ]
    yield "lecturas", Case(reads, _with_position())
    yield "lecturas sin terminal", Case(reads, _set(connected=False))
    yield "lecturas sin broker", Case(reads[:1], _set(terminal__connected=False))
    yield "cuenta real", Case([("get_account", ())], _set(account__trade_mode=2))
    yield "cuenta de concurso", Case([("get_account", ())], _set(account__trade_mode=1))


def _bar_cases() -> Iterator[tuple[str, Case]]:
    end = SERVER_NOW
    yield (
        "velas",
        Case(
            [
                ("get_bars", ("XAUUSD", "M1", 2, True, True)),
                ("get_bars", ("XAUUSD", "H1", 2, True, True)),
                ("get_bars_before", ("XAUUSD", "M15", end - 1800, 3)),
                ("get_bars_before", ("XAUUSD", "M15", end - 1801, 3)),
                ("get_bars_before", ("XAUUSD", "M15", 1000, 3)),
                ("get_bars_range", ("XAUUSD", "H4", end - 30000, end)),
                ("get_bars_range", ("XAUUSD", "H4", 0, 10)),
            ]
        ),
    )
    wanted: list[Call] = [("get_history", ("XAUUSD", "M15", want, True, True)) for want in (3, 5000)]
    yield "historial de velas", Case(wanted)
    yield "historial con pocas velas permitidas", Case(wanted, _set(terminal__maxbars=10))
    yield "historial sin límite conocido", Case(wanted, _set(terminal__maxbars=0))


def _position_cases() -> Iterator[tuple[str, Case]]:
    yield "posiciones de todos los orígenes", Case([("get_positions", ("XAUUSD",))], _origins)
    tickets = (*range(100, 108), 200, 201, 202, 300, 301, 999)
    yield "estado de las posiciones", Case([("position_status", (ticket,)) for ticket in tickets], _history)
    yield "historial de la cuenta", Case([("get_trade_history", ())], _history)
    yield (
        "resultados diarios",
        Case([("get_account_daily_results", ("XAUUSD", days)) for days in (1, 5, 10)], _history),
    )


def _open_cases() -> Iterator[tuple[str, Case]]:
    yield "abrir compra y venta", Case([_open(), _open(side="short", lot=0.1)])
    yield "abrir en otro símbolo", Case([_open(symbol="EURUSD+", sl=0.00201, tp=0.00403)])
    yield "abrir cada agente", Case([_open(magic=magic) for magic in (26112026, 26112027, 26112029)])
    yield "abrir con comentario largo", Case([_open(comment="agente breakout con un nombre larguísimo M30")])
    for mode in (0, 2, 3):
        yield f"abrir con modo de llenado {mode}", Case([_open()], _gold(filling_mode=mode))
    yield (
        "abrir con niveles fijos",
        Case([_open_at("long", 2645.004, 2670.0, 2655.0), _open_at("short", 2655.0, 2630.0)]),
    )
    passed = {
        "SL": (_open_at("long", 2650.35, 2670.0), _open_at("short", 2650.1, 2630.0)),
        "TP1": (_open_at("long", 2645.0, 2670.0, 2650.35), _open_at("short", 2655.0, 2630.0, 2650.1)),
        "TP": (_open_at("long", 2645.0, 2650.35), _open_at("short", 2655.0, 2650.1)),
    }
    for name, calls in passed.items():
        yield f"abrir con el precio más allá del {name}", Case(list(calls))
    yield "abrir con niveles demasiado cerca", Case([_open(sl=0.2), _open(tp=0.1), _open(sl=0.21, tp=0.21)])
    blocked = {
        "sin terminal": _set(connected=False),
        "con el trading algorítmico apagado": _set(terminal__trade_allowed=False),
        "con la cuenta bloqueada": _set(account__trade_allowed=False),
        "con los programas bloqueados": _set(account__trade_expert=False),
        "en netting con otra posición": _with_position(then=_set(account__margin_mode=0)),
        "en netting sin posiciones": _set(account__margin_mode=0),
        "sin poder validarla": _set(check=None),
        "sin que la acepten": _set(check=(10019, "No money")),
        "con otro ticket de posición": _other_ticket,
        "sin ver aún la posición": _lost_position,
    }
    for name, prepare in blocked.items():
        yield f"abrir {name}", Case([_open()], prepare)


def _change_cases() -> Iterator[tuple[str, Case]]:
    modify: Call = ("modify_position", (TICKET, 2646.504, 2668.0))
    closes: list[Call] = [("close_position", (TICKET, "bot cierre M15 con un comentario largo"))]
    partial: list[Call] = [("close_position", (TICKET, "TP1 parcial", volume)) for volume in (0.01, 0.5)]
    yield "modificar", Case([modify, modify])
    yield "modificar la posición", Case([modify, modify], _with_position())
    yield "modificar sin cambios según MetaTrader", Case([modify], _with_position(then=_reply(retcode=10025)))
    yield "cerrar", Case(closes, _with_position())
    yield "cerrar una venta", Case(closes, _with_position(type=1))
    yield "cerrar por partes", Case([*partial, *partial], _with_position())
    yield "cerrar una que ya no está", Case(closes)
    blocked = {
        "sin terminal": _set(connected=False),
        "con el trading algorítmico apagado": _set(terminal__trade_allowed=False),
        "sin poder validarlo": _set(check=None),
        "sin que lo acepten": _set(check=(10016, "Invalid stops")),
        "sin precio": _set(ticks={}),
    }
    for name, prepare in blocked.items():
        yield f"modificar y cerrar {name}", Case([modify, *closes], _with_position(then=prepare))


def _refusal_cases() -> Iterator[tuple[str, Case]]:
    """Todas las respuestas posibles de MetaTrader a cada tipo de orden."""
    operations: dict[str, tuple[Call, Callable[..., Callable[[FakeMetaTrader], None]]]] = {
        "abrir": (_open(), lambda then: then),
        "modificar": (("modify_position", (TICKET, 2646.5, 2668.0)), lambda then: _with_position(then=then)),
        "cerrar": (("close_position", (TICKET, "cierre")), lambda then: _with_position(then=then)),
    }
    for name, (call, wrap) in operations.items():
        for code in RETCODES:
            yield f"{name}: respuesta {code}", Case([call], wrap(_reply(retcode=code, comment=f"Reply {code}")))
        for code in (-1, -2, -7, -8, -10001, -10002, -10004, -10005):
            yield f"{name}: sin respuesta {code}", Case([call], wrap(_reply(error=(code, f"Error {code}"))))


CASES: dict[str, Case] = {
    name: case
    for group in (_connection_cases, _bar_cases, _position_cases, _open_cases, _change_cases, _refusal_cases)
    for name, case in group()
}
