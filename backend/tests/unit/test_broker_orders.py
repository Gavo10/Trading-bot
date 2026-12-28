"""Seguridad y errores de las órdenes que la comparación con el original no cubre."""

import re
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import SecretStr

from app import repositories
from app.domain.broker import Fill, OpenStatus
from app.domain.models import Side
from app.repositories.broker import mt5_client
from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError, OrderRejectedError
from app.repositories.broker.mt5_account import MAGICS
from app.repositories.broker.mt5_market import Mt5Config
from app.repositories.broker.mt5_orders import Mt5Orders
from tests.fakes.metatrader import SERVER_NOW, FakeMetaTrader, Reply, make_deal, make_position

TICKET = 900
Order = Callable[[Mt5Orders], object]

ORDERS: dict[str, Order] = {
    "abrir": lambda broker: broker.open_by_distance("XAUUSD", "long", 0.01, 5.0, 25.0, "bot", "app"),
    "abrir con niveles fijos": lambda broker: broker.open_at_levels("XAUUSD", "long", 0.01, 2640.0, 2670.0, "TG"),
    "modificar": lambda broker: broker.modify_position(TICKET, 2646.0, 2668.0),
    "cerrar": lambda broker: broker.close_position(TICKET, "cierre"),
    "cerrar una parte": lambda broker: broker.close_position(TICKET, "TP1 parcial", 0.01),
}


def broker_with(fake: FakeMetaTrader, *, allow_real_account: bool = False) -> Mt5Orders:
    fake.positions = [make_position(TICKET)]
    config = Mt5Config(symbol="XAUUSD", symbols=("XAUUSD",), allow_real_account=allow_real_account)
    return Mt5Orders(fake, config)


def set_account_mode(fake: FakeMetaTrader, mode: int) -> None:
    assert fake.account is not None
    fake.account.trade_mode = mode


# ---------- Cuenta real ----------


@pytest.mark.parametrize("mode", [FakeMetaTrader.ACCOUNT_TRADE_MODE_REAL, FakeMetaTrader.ACCOUNT_TRADE_MODE_CONTEST, 9])
@pytest.mark.parametrize("order", ORDERS.values(), ids=ORDERS)
def test_account_that_is_not_demo_needs_permission(order: Order, mode: int) -> None:
    fake = FakeMetaTrader()
    set_account_mode(fake, mode)

    with pytest.raises(OrderRejectedError, match="ALLOW_REAL_ACCOUNT"):
        order(broker_with(fake))

    assert fake.sent == []


@pytest.mark.parametrize("order", ORDERS.values(), ids=ORDERS)
def test_account_is_checked_before_every_order(order: Order) -> None:
    """Se puede cambiar de cuenta en el terminal con el programa en marcha."""
    fake = FakeMetaTrader()
    broker = broker_with(fake)
    broker.connect()
    broker.modify_position(TICKET, 2645.5, 2669.0)
    set_account_mode(fake, FakeMetaTrader.ACCOUNT_TRADE_MODE_REAL)

    with pytest.raises(OrderRejectedError, match="no es demo"):
        order(broker)

    assert len(fake.sent) == 1


@pytest.mark.parametrize("order", ORDERS.values(), ids=ORDERS)
def test_demo_sends_and_real_sends_with_permission(order: Order) -> None:
    demo, real = FakeMetaTrader(), FakeMetaTrader()
    set_account_mode(real, FakeMetaTrader.ACCOUNT_TRADE_MODE_REAL)

    order(broker_with(demo))
    order(broker_with(real, allow_real_account=True))

    assert len(demo.sent) == 1
    assert demo.sent == real.sent


@pytest.mark.parametrize("order", ORDERS.values(), ids=ORDERS)
def test_no_account_means_no_order(order: Order) -> None:
    fake = FakeMetaTrader()
    fake.account = None

    with pytest.raises(OrderRejectedError, match="no responde"):
        order(broker_with(fake))

    assert fake.sent == []


# ---------- Contraseña y librería ----------


def test_password_is_not_in_repr_errors_or_logs(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("DEBUG")
    fake = FakeMetaTrader()
    config = Mt5Config(symbol="XAUUSD", symbols=("XAUUSD",), login=1, password=SecretStr("inventada"), server="Demo")
    broker = Mt5Orders(fake, config)
    broker.connect()
    fake.can_initialize = False
    with pytest.raises(BrokerConnectionError) as error:
        broker.connect()
    broker.reconnect()

    assert fake.initialized[0]["password"] == "inventada"
    assert "inventada" not in f"{config!r} {error.value!r} {caplog.text}"


def test_only_one_module_sends_orders_and_one_imports_the_library() -> None:
    sources = {path.name: path.read_text(encoding="utf-8") for path in Path(repositories.__path__[0]).rglob("*.py")}

    assert [name for name, text in sources.items() if ".order_send(" in text] == ["mt5_orders.py"]
    assert [name for name, text in sources.items() if '("MetaTrader5")' in text] == ["mt5_child.py"]
    assert not any("import MetaTrader5" in text for text in sources.values())


# ---------- Órdenes en duda ----------


def test_stop_refused_after_partial_close_leaves_the_partial_done() -> None:
    """Lo que provoca F1: el parcial entró y el cambio de SL no."""
    fake = FakeMetaTrader()
    broker = broker_with(fake)
    fake.replies = [Reply(executes=True), Reply(10016, "Invalid stops")]

    assert broker.close_position(TICKET, "TP1 parcial", 0.01)
    with pytest.raises(OrderRejectedError, match="10016"):
        broker.modify_position(TICKET, 2650.0, 2670.0)

    status = broker.position_status(TICKET)
    assert isinstance(status, OpenStatus)
    assert (status.volume, status.sl) == (0.02, 2640.0)


def test_lost_answer_can_be_checked_afterwards() -> None:
    fake = FakeMetaTrader()
    broker = broker_with(fake)
    fake.replies = [Reply(executes=True, error=(-10005, "Internal timeout")), Reply(10012, "Canceled by timeout")]
    comment = "agente ob H1>M15 con un texto largo"

    for symbol in ("XAUUSD", "EURUSD+"):
        with pytest.raises(OrderOutcomeUnknownError, match="compruébalo"):
            broker.open_by_distance(symbol, "short", 0.02, 4.0, 20.0, comment, "zones")

    found = broker.find_fill("XAUUSD", "short", "zones", comment, SERVER_NOW)
    assert found == Fill(5001, 2650.1, 2654.1, 2630.1, 0.02, SERVER_NOW)
    assert broker.find_fill("EURUSD+", "short", "zones", comment, SERVER_NOW) is None
    assert len(fake.sent) == 2


def test_find_fill_matches_symbol_opener_and_time() -> None:
    fake = FakeMetaTrader()
    broker = broker_with(fake)
    fake.positions = [
        make_position(1, magic=MAGICS["zones"], comment="agente ob", time=SERVER_NOW - 1),
        make_position(2, magic=MAGICS["auto"], comment="agente ob", time=SERVER_NOW),
        make_position(3, magic=MAGICS["zones"], comment="agente ob", time=SERVER_NOW, symbol="EURUSD+"),
    ]

    assert broker.find_fill("XAUUSD", "long", "zones", "agente ob", SERVER_NOW) is None


def test_find_fill_prefers_the_comment_but_does_not_require_it() -> None:
    fake = FakeMetaTrader()
    broker = broker_with(fake)
    fake.positions = [make_position(1, magic=MAGICS["app"], comment="cambiado por el broker", time=SERVER_NOW)]

    first = broker.find_fill("XAUUSD", "long", "app", "bot rsi M15", SERVER_NOW)
    fake.positions.append(make_position(2, magic=MAGICS["app"], comment="bot rsi M15", time=SERVER_NOW))
    second = broker.find_fill("XAUUSD", "long", "app", "bot rsi M15", SERVER_NOW)

    assert first is not None
    assert second is not None
    assert (first.ticket, second.ticket) == (1, 2)


def test_find_fill_skips_the_other_side_and_the_known_tickets() -> None:
    fake = FakeMetaTrader()
    broker = broker_with(fake)
    fake.positions = [make_position(1, magic=MAGICS["app"], comment="bot rsi M15", time=SERVER_NOW)]
    fake.deals = [make_deal(7, magic=MAGICS["app"], time=SERVER_NOW + 1, price=2650.3)]

    def find(side: Side, exclude: set[int]) -> int | None:
        fill = broker.find_fill("XAUUSD", side, "app", "bot rsi M15", SERVER_NOW, exclude)
        return fill.ticket if fill else None

    assert find("long", set()) == 1
    assert find("long", {1}) == 7
    assert find("long", {1, 7}) is None
    assert find("short", set()) is None


def test_find_fill_sees_a_position_already_closed() -> None:
    fake = FakeMetaTrader()
    broker = broker_with(fake)
    fake.deals = [
        make_deal(7, magic=MAGICS["telegram"], time=SERVER_NOW + 1, price=2650.3),
        make_deal(7, magic=0, time=SERVER_NOW + 5, entry=1, type=1, reason=4),
    ]

    assert broker.find_fill("XAUUSD", "long", "telegram", "TG", SERVER_NOW) == Fill(
        7, 2650.3, 0.0, 0.0, 0.03, SERVER_NOW + 1
    )


def test_find_fill_without_connection_does_not_say_there_is_none() -> None:
    fake = FakeMetaTrader()
    broker = broker_with(fake)
    fake.connected = False

    with pytest.raises(BrokerConnectionError):
        broker.find_fill("XAUUSD", "long", "app", "bot", SERVER_NOW)


def test_every_call_of_the_client_is_allowed_in_the_metatrader_process() -> None:
    """Una lectura nueva que se olvida en OPERATIONS falla en el otro proceso con un 500."""
    source = Path(mt5_client.__file__).read_text(encoding="utf-8")
    called = set(re.findall(r"Mt5(?:Market|Account|Orders)\.(\w+)", source))
    assert called
    assert called <= set(Mt5Orders.OPERATIONS)
