"""Envío de órdenes: ninguna se repite sola ni se pierde, pase lo que pase con la respuesta."""

import ast
import asyncio
from collections.abc import Coroutine
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.domain.lifecycle import AUTO_REMOVE_SECONDS, DOUBT_SECONDS
from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError, OrderRejectedError
from app.repositories.broker.rules import DailyTotals
from app.services import order_service
from app.services.daily_service import DailyService
from app.services.errors import NotAllowedError, NotFoundError
from tests.characterization.service_cases import signal, zone_signal
from tests.fakes.broker import Reply
from tests.fakes.desk import ServiceDesk
from tests.fakes.market import GOLD, START

ID = signal()["id"]
OPEN = ("open", "XAUUSD+", "long", 0.03, 5.0, 25.0, "bot pullback M15", "app")
LOST = OrderOutcomeUnknownError("sin respuesta")
REJECTED = OrderRejectedError("No money")


def run(work: Coroutine[Any, Any, Any]) -> Any:
    return asyncio.run(work)


async def lose_opening(desk: ServiceDesk, *, executes: bool) -> None:
    desk.broker.replies = [Reply(LOST, executes=executes)]
    with pytest.raises(OrderOutcomeUnknownError):
        await desk.accept(ID)


def test_only_order_service_sends_orders() -> None:
    forbidden = {"open_by_distance", "open_at_levels", "modify_position"}
    senders = {}
    for path in Path(order_service.__file__).parent.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        used = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        senders[path.name] = bool(used & forbidden) or "Trading" in names
    assert [name for name, sends in senders.items() if sends] == ["order_service.py"]


# ---------- Abrir ----------


def test_double_click_sends_one_order(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        first, second = await asyncio.gather(desk.accept(ID), desk.accept(ID), return_exceptions=True)
        assert desk.broker.orders == [OPEN]
        assert first is None
        assert isinstance(second, NotAllowedError)

    run(scenario())


def test_the_attempt_is_on_disk_before_the_order_leaves(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        desk.broker.gate = asyncio.Event()
        task = asyncio.create_task(desk.accept(ID))
        await asyncio.sleep(0.01)
        desk.restart()  # como si el programa se hubiera cerrado aquí
        attempt = desk.signal.opening
        assert attempt is not None
        assert attempt.since == START
        with pytest.raises(NotAllowedError, match="No se sabe si la orden"):
            await desk.accept(ID)
        await desk.cycle()
        assert (desk.signal.ticket, desk.signal.opening, desk.signal.status) == (101, None, "accepted")
        task.cancel()

    run(scenario())


def test_cancelled_request_still_registers_the_order(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        desk.broker.gate = asyncio.Event()
        task = asyncio.create_task(desk.accept(ID))
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert desk.orders.busy
        desk.broker.gate.set()
        await desk.orders.finish()
        desk.restart()
        assert desk.signal.ticket == 101

    run(scenario())


@pytest.mark.parametrize("error", [REJECTED, BrokerConnectionError("sin conexión")])
def test_rejected_opening_can_be_retried(tmp_path: Path, error: Exception) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        desk.broker.replies = [Reply(error)]
        with pytest.raises(type(error)):
            await desk.accept(ID)
        assert (desk.signal.opening, desk.signal.note, desk.signal.status) == (None, None, "pending")
        await desk.accept(ID)
        assert desk.broker.orders == [OPEN, OPEN]

    run(scenario())


def test_nothing_is_sent_without_a_price(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        desk.broker.responds = False
        with pytest.raises(OrderRejectedError, match="no hay precio"):
            await desk.accept(ID)
        assert (desk.broker.orders, desk.signal.opening) == ([], None)

    run(scenario())


# ---------- Apertura en duda ----------


def test_doubtful_opening_is_found_and_never_resent(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        await lose_opening(desk, executes=True)
        await desk.cycle()
        assert desk.broker.orders == [OPEN]
        assert (desk.signal.ticket, desk.signal.sl, desk.signal.agent) == (101, 2645.2, None)

    run(scenario())


def test_doubtful_signal_cannot_be_touched(tmp_path: Path) -> None:
    """Ni el usuario, ni un agente, ni el paso del tiempo."""

    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        await lose_opening(desk, executes=False)
        with pytest.raises(NotAllowedError):
            await desk.decide(ID, "reject")
        desk.set_verdicts({("pullback", "M15"): "rentable"})
        desk.restart()
        await desk.set_agent("auto", True)
        desk.agents._since["auto"] = 0.0
        desk.clock.now += AUTO_REMOVE_SECONDS + 30
        await desk.cycle()
        await desk.set_agent("patterns", False)
        assert desk.broker.orders == [OPEN]
        assert (desk.signal.status, desk.signal.agent_tried) == ("pending", ())

    run(scenario())


def test_order_that_never_appears_is_given_up_without_resending(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        await lose_opening(desk, executes=False)
        desk.clock.now += DOUBT_SECONDS - 1
        await desk.cycle()
        assert desk.signal.status == "pending"

        desk.clock.now += 2
        desk.broker.responds = False  # sin poder mirar, no se descarta
        await desk.cycle()
        assert desk.signal.status == "pending"

        desk.broker.responds = True
        await desk.cycle()
        desk.restart()
        await desk.cycle()
        assert (desk.signal.status, desk.signal.ticket) == ("missed", None)
        assert "no se enviará otra" in (desk.signal.note or "")
        assert [s.id for s in desk.book.visible()] == [ID]
        with pytest.raises(NotAllowedError):
            await desk.accept(ID)

        desk.broker.execute_late()  # entra después: se ve como posición de fuera
        assert [ticket for ticket, _ in await desk.cycle()] == [101]
        await desk.decide(ID, "decline")
        assert desk.broker.orders == [OPEN]

    run(scenario())


def test_late_order_is_found_before_the_deadline(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        await lose_opening(desk, executes=False)
        desk.clock.now += 120
        await desk.cycle()
        desk.broker.price(2651.0, seconds=120)
        desk.broker.execute_late()
        await desk.cycle()
        assert (desk.signal.ticket, desk.signal.entry) == (101, 2651.2)

    run(scenario())


def test_known_tickets_are_not_taken_as_the_lost_order(tmp_path: Path) -> None:
    """Otra señal de la misma estrategia se abrió en el mismo segundo, con el mismo comentario."""

    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal(2), signal(1)])
        await desk.accept(signal(2)["id"])
        await lose_opening(desk, executes=False)
        await desk.cycle()
        assert desk.book.get(ID).ticket is None
        desk.broker.execute_late()
        await desk.cycle()
        assert desk.book.get(ID).ticket == 102

    run(scenario())


def test_another_opening_waits_while_one_is_in_doubt(tmp_path: Path) -> None:
    """Si entraran las dos, no se sabría cuál es de cada señal."""

    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal(1), signal(2)])
        await lose_opening(desk, executes=False)
        with pytest.raises(NotAllowedError, match="otra orden sin confirmar"):
            await desk.accept(signal(2)["id"])
        assert desk.broker.orders == [OPEN]

    run(scenario())


def test_lost_order_already_closed_keeps_its_levels(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        await lose_opening(desk, executes=True)
        desk.broker.finish(101, "lost", 2645.2)
        await desk.cycle()
        assert (desk.signal.ticket, desk.signal.outcome, desk.signal.pnl) == (101, "lost", -15.0)
        assert (desk.signal.sl, desk.signal.tps) == (2645.2, (2655.2, 2660.2, 2675.2))

    run(scenario())


def test_agent_opening_in_doubt(tmp_path: Path) -> None:
    """Se busca con el número mágico del agente y ocupa su estrategia."""

    async def scenario() -> None:
        ids = [zone_signal(n)["id"] for n in (1, 2)]
        desk = ServiceDesk(tmp_path, [zone_signal(1), zone_signal(2)])
        desk.set_verdicts({("ob", "M15"): "rentable"})
        await desk.set_agent("zones", True)
        desk.broker.replies = [Reply(LOST, executes=True)]
        await desk.cycle()
        assert "una a la vez" in (desk.book.get(ids[1]).note or "")
        await desk.cycle()
        assert (desk.book.get(ids[0]).ticket, desk.book.get(ids[0]).agent) == (101, "zones")
        assert len(desk.broker.orders) == 1

    run(scenario())


# ---------- Cerrar ----------


async def opened(folder: Path, *signals: dict[str, Any]) -> ServiceDesk:
    desk = ServiceDesk(folder, list(signals) or [signal()])
    for item in signals or [signal()]:
        await desk.accept(item["id"])
    desk.broker.orders.clear()
    return desk


def test_double_close_sends_one_order(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        results = await asyncio.gather(desk.close(ID), desk.close(ID), return_exceptions=True)
        assert [type(result) for result in results] == [type(None), NotAllowedError]
        assert desk.broker.orders == [("close", 101, "bot cierre M15", None)]
        assert desk.signal.status == "archived"

    run(scenario())


def test_lost_close_that_worked_is_registered(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(LOST, executes=True)]
        await desk.close(ID)
        assert (desk.signal.outcome, desk.signal.pnl) == ("closed", -0.6)

    run(scenario())


def test_lost_close_that_enters_later_is_registered_by_the_cycle(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(LOST)]
        with pytest.raises(OrderOutcomeUnknownError):
            await desk.close(ID)
        await desk.cycle()
        assert desk.signal.outcome is None
        assert [s.id for s in desk.book.visible()] == [ID]
        desk.broker.execute_late()
        await desk.cycle()
        assert desk.signal.outcome == "closed"
        assert len(desk.broker.orders) == 1

    run(scenario())


def test_card_comes_back_if_the_position_is_still_open(tmp_path: Path) -> None:
    """MetaTrader aceptó el cierre, pero la posición sigue ahí. El original la dejaba oculta."""

    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.book.mark_closing(ID)
        assert desk.book.visible() == []
        await desk.cycle()
        assert [s.id for s in desk.book.visible()] == [ID]

    run(scenario())


def test_group_close_registers_what_closed_when_another_fails(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path, signal(1), signal(2), signal(3))
        desk.broker.replies = [Reply(), Reply(LOST), Reply(BrokerConnectionError("sin conexión"))]
        closed, pnl, gone, failures = await desk.close_group("all")
        assert (closed, pnl, gone) == (1, -0.6, 0)
        assert failures == [
            {"tickets": [102], "message": "sin respuesta"},
            {"tickets": [103], "message": "sin conexión"},
        ]
        assert {s.ticket: s.outcome for s in desk.book.executed()} == {101: "closed", 102: None, 103: None}

    run(scenario())


def test_external_position_of_another_symbol_is_not_closed(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        await desk.orders.close_position(GOLD, 999)
        assert desk.broker.orders == []

    run(scenario())


# ---------- Cambiar niveles ----------


@pytest.mark.parametrize(("executes", "close_at"), [(True, 1), (False, None)])
def test_lost_target_change_is_checked_in_the_position(tmp_path: Path, executes: bool, close_at: int | None) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(LOST, executes=executes)]
        result = await asyncio.gather(desk.close_at(ID, 1), return_exceptions=True)
        assert isinstance(result[0], OrderOutcomeUnknownError) is not executes
        assert desk.signal.close_at == close_at
        assert desk.broker.orders == [("modify", 101, 2645.2, 2655.2)]

    run(scenario())


# ---------- SL y TP arrastrados en la gráfica ----------


def test_a_moved_target_is_where_close_at_comes_back(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.price(2651.0)
        await desk.move_levels(ID, tp=2668.4)
        await desk.close_at(ID, 1)
        await desk.close_at(ID, 2)
        await desk.close_at(ID, None)
        assert desk.broker.orders == [
            ("modify", 101, 2645.2, 2668.4),
            ("modify", 101, 2645.2, 2655.2),
            ("modify", 101, 2645.2, 2660.2),
            ("modify", 101, 2645.2, 2668.4),
        ]
        assert (desk.signal.tp, desk.signal.close_at, desk.signal.final_tp) == (2668.4, None, None)

    run(scenario())


def test_a_target_moved_in_metatrader_also_comes_back(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.price(2651.0)
        await desk.broker.modify_position(101, 2645.2, 2690.0)  # desde MetaTrader
        desk.broker.orders.clear()
        await desk.close_at(ID, 2)
        desk.restart()
        await desk.close_at(ID, None)
        assert desk.broker.orders == [("modify", 101, 2645.2, 2660.2), ("modify", 101, 2645.2, 2690.0)]

    run(scenario())


def test_moving_the_target_replaces_close_at_and_the_stop_stays(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.price(2651.0)
        await desk.close_at(ID, 2)
        await desk.move_levels(ID, sl=2648.06)
        assert desk.signal.close_at == 2
        await desk.move_levels(ID, tp=2657.0)
        moved = desk.signal
        assert (moved.sl, moved.tp, moved.close_at) == (2648.06, 2657.0, None)
        await desk.close_at(ID, 1)
        assert desk.broker.orders[-1] == ("modify", 101, 2648.06, 2655.2)

    run(scenario())


def test_stop_and_target_move_together_in_one_order(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.price(2651.0)
        await desk.move_levels(ID, sl=2647.5, tp=2668.4)
        assert desk.broker.orders == [("modify", 101, 2647.5, 2668.4)]
        assert (desk.signal.sl, desk.signal.tp) == (2647.5, 2668.4)

    run(scenario())


@pytest.mark.parametrize(
    ("levels", "message"),
    [
        ({"sl": 2652.0}, "El SL de una compra tiene que quedar por debajo del precio actual"),
        ({"tp": 2649.0}, "El TP de una compra tiene que quedar por encima del precio actual"),
        ({}, "Falta el precio"),
    ],
)
def test_levels_on_the_wrong_side_are_not_sent(tmp_path: Path, levels: dict[str, float], message: str) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.price(2651.0)
        with pytest.raises(NotAllowedError, match=message):
            await desk.move_levels(ID, **levels)
        assert desk.broker.orders == []

    run(scenario())


def test_levels_of_a_closed_trade_cannot_move(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        await desk.close(ID)
        desk.broker.orders.clear()
        with pytest.raises(NotAllowedError, match="ya está cerrada"):
            await desk.move_levels(ID, sl=2640.0)
        assert desk.broker.orders == []

    run(scenario())


def test_levels_of_an_external_position(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [])
        desk.broker.price(2651.0)
        desk.broker.add_external(900)
        await desk.orders.move_position_levels(GOLD, 900, 2642.5, None)
        assert desk.broker.orders == [("modify", 900, 2642.5, 2670.0)]
        with pytest.raises(NotAllowedError, match="ya está cerrada"):
            await desk.orders.move_position_levels(GOLD, 901, 2640.0, None)

    run(scenario())


def test_unknown_signal(tmp_path: Path) -> None:
    with pytest.raises(NotFoundError):
        run(ServiceDesk(tmp_path, []).close(ID))


def test_a_manual_order_opens_as_the_app_with_its_levels(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [])
        fill = await desk.orders.open_manual(desk.book.spec, "short", 0.02, 2660.0, 2640.0)
        assert desk.broker.orders == [
            ("open_at", "XAUUSD+", "short", 0.02, 2660.0, 2640.0, "Venta a mano", None, "app")
        ]
        assert fill.ticket not in desk.book.open_tickets()  # sale entre las abiertas fuera del bot
        with pytest.raises(NotAllowedError, match="entre"):
            await desk.orders.open_manual(desk.book.spec, "long", 0.001, 2640.0, 2660.0)

    asyncio.run(scenario())


def test_the_calendar_reads_a_whole_month(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [])
        desk.broker.daily = DailyTotals(date(2026, 2, 27)).between(date(2026, 2, 1), date(2026, 2, 28))
        report = await DailyService(desk.broker, desk.book, [desk.book]).month(2026, 2)
        assert desk.broker.months == [(date(2026, 2, 1), date(2026, 2, 28))]
        assert report is not None
        assert [day.isoformat() for day, _ in report.operated][::27] == ["2026-02-01", "2026-02-28"]
        assert len(report.account["all"]) == 28

    asyncio.run(scenario())


def test_a_manual_order_without_levels_gets_40_pips_and_one_and_a_half(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [])
        await desk.orders.open_manual(desk.book.spec, "long", 0.01, None, None)
        assert desk.broker.orders[-1] == ("open", "XAUUSD+", "long", 0.01, 4.0, 6.0, "Compra a mano", "app")
        await desk.orders.open_manual(desk.book.spec, "short", 0.01, None, 2640.0)
        price = desk.broker.now.bid
        (_, _, _, _, sl, tp, *_) = desk.broker.orders[-1]
        assert tp == 2640.0
        assert sl == round(price + (price - 2640.0) / 1.5, 2)

    asyncio.run(scenario())
