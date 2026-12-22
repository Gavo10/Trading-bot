"""Escalera y trailing cuando MetaTrader rechaza, no responde o el programa se reinicia a medias."""

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from app.domain import exits
from app.domain.lifecycle import DOUBT_SECONDS
from app.repositories.broker.errors import OrderOutcomeUnknownError, OrderRejectedError
from tests.characterization.service_cases import flat_bars, signal
from tests.fakes.broker import Reply
from tests.fakes.desk import ServiceDesk
from tests.fakes.market import START

ID = signal()["id"]
LOST = OrderOutcomeUnknownError("sin respuesta")
REJECTED = OrderRejectedError("Invalid stops")
PART_1 = ("close", 101, "TP1 parcial", 0.01)
PART_2 = ("close", 101, "TP2 parcial", 0.01)
BREAK_EVEN = ("modify", 101, 2650.2, 2675.2)
STOP_TP1 = ("modify", 101, 2655.2, 2675.2)


def run(work: Coroutine[Any, Any, Any]) -> Any:
    return asyncio.run(work)


async def opened(folder: Path) -> ServiceDesk:
    desk = ServiceDesk(folder, [signal()])
    await desk.accept(ID)
    desk.broker.orders.clear()
    return desk


async def at(desk: ServiceDesk, bid: float, after: float = 6.0) -> None:
    desk.broker.price(bid)
    desk.clock.now += after
    await desk.cycle()


def test_only_the_stop_is_retried(tmp_path: Path) -> None:
    """También si entretanto el programa se reinicia y el precio vuelve por debajo de TP1."""

    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(), Reply(REJECTED)]
        await at(desk, 2655.5)
        assert (desk.signal.stage, desk.signal.stop_pending) == (1, True)
        assert "Invalid stops" in (desk.signal.note or "")

        await at(desk, 2654.0, after=2)  # aún no toca reintentar
        assert desk.broker.orders == [PART_1, BREAK_EVEN]
        desk.restart()
        await at(desk, 2653.0)
        await at(desk, 2653.0)
        assert desk.broker.orders == [PART_1, BREAK_EVEN, BREAK_EVEN]
        assert (desk.signal.stage, desk.signal.stop_pending) == (1, False)

    run(scenario())


@pytest.mark.parametrize("executes", [True, False])
def test_restart_with_the_partial_sent(tmp_path: Path, executes: bool) -> None:
    """El programa se cierra entre enviar el parcial y saber si entró: deciden los lotes de la posición."""

    async def scenario() -> None:
        desk = await opened(tmp_path)
        if executes:
            await desk.broker.close_position(101, "TP1 parcial", 0.01)
            desk.broker.orders.clear()
        desk.book.begin_partial(ID, 1, 0.01, 0.03)
        desk.restart()
        await at(desk, 2655.5)
        assert desk.broker.orders == [BREAK_EVEN]
        assert desk.signal.stage == (1 if executes else 0)
        assert (desk.signal.partial is None) is executes

    run(scenario())


def test_lost_partial_is_not_repeated_until_it_is_clear(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(LOST)]
        await at(desk, 2655.5)
        await at(desk, 2655.5)
        await at(desk, 2655.5, after=DOUBT_SECONDS - 20)
        assert desk.broker.orders == [PART_1, BREAK_EVEN]  # el SL no espera
        await at(desk, 2655.5, after=20)
        assert desk.broker.orders == [PART_1, BREAK_EVEN, PART_1]
        assert (desk.signal.stage, desk.broker.deals[101].position.volume) == (1, 0.02)

    run(scenario())


def test_lost_partial_that_enters_late(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(LOST)]
        await at(desk, 2655.5)
        desk.broker.execute_late()
        await at(desk, 2655.5)
        assert desk.broker.orders == [PART_1, BREAK_EVEN]
        assert (desk.signal.stage, desk.signal.partial, desk.signal.stop_pending) == (1, None, False)

    run(scenario())


def test_lost_stop_change(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(), Reply(LOST, executes=True)]
        await at(desk, 2655.5)
        await at(desk, 2655.5)
        assert desk.broker.orders == [PART_1, BREAK_EVEN]
        assert not desk.signal.stop_pending

    run(scenario())


def test_jump_over_two_targets(tmp_path: Path) -> None:
    """Se rechaza el segundo parcial: el primero queda hecho con su SL, y solo se repite el segundo."""

    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(), Reply(REJECTED)]
        await at(desk, 2661.0)
        assert desk.broker.orders == [PART_1, PART_2, BREAK_EVEN]
        assert desk.signal.stage == 1
        await at(desk, 2661.0)
        assert desk.broker.orders == [PART_1, PART_2, BREAK_EVEN, PART_2, STOP_TP1]
        assert desk.broker.deals[101].position.volume == 0.01

    run(scenario())


def test_jump_with_the_second_partial_in_doubt(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.replies = [Reply(), Reply(LOST, executes=True)]
        await at(desk, 2661.0)
        await at(desk, 2661.0)
        assert desk.broker.orders == [PART_1, PART_2, STOP_TP1]
        assert (desk.signal.stage, desk.broker.deals[101].position.volume) == (2, 0.01)

    run(scenario())


def test_position_closed_before_the_partial(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.finish(101, "won", 2675.2)
        await at(desk, 2676.0)
        assert desk.broker.orders == []
        assert (desk.signal.outcome, desk.signal.pnl) == ("won", 75.0)

    run(scenario())


def test_exits_wait_for_an_order_in_progress(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        desk.broker.gate = asyncio.Event()
        closing = asyncio.create_task(desk.close(ID))
        await asyncio.sleep(0.01)
        await at(desk, 2655.5)
        assert desk.broker.orders == [("close", 101, "bot cierre M15", None)]
        desk.broker.gate.set()
        await closing

    run(scenario())


def test_trailing_after_restart_does_not_loosen_the_stop(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = await opened(tmp_path)
        await at(desk, 2655.5)
        desk.broker.series["M15"] = flat_bars([2650.0, 2666.0, 2665.0], 900, START + 1805)
        await at(desk, 2659.0)
        trailed = desk.broker.orders[-1]
        assert trailed == ("modify", 101, 2658.5, 2675.2)  # 3 ATR de 2,5 bajo el mejor cierre
        desk.broker.series["M15"] = flat_bars([2650.0, 2666.0, 2659.0, 2659.0], 900, START + 2705)
        desk.restart()
        await at(desk, 2659.0)
        assert desk.broker.orders[-1] == trailed

    run(scenario())


def test_trailing_ignores_small_steps() -> None:
    assert exits.next_trail_stop("long", 2650.0, 2655.0, 2660.0, 2652.3, 2) is None  # menos de 0,1 ATR
    assert exits.next_trail_stop("long", 2650.0, 2655.0, 2660.0, 2652.2, 2) == 2652.5
    assert exits.next_trail_stop("short", 2650.0, 2645.0, 2640.0, 2647.8, 2) == 2647.5
    assert exits.next_trail_stop("short", 2650.0, 2645.0, 2640.0, 2647.4, 2) is None


def test_partial_leaves_the_minimum_open() -> None:
    assert exits.partial(0.02, 0.03, 0.01, 0.01) == 0.02
    assert exits.partial(0.02, 0.02, 0.01, 0.01) == 0.01
    assert exits.partial(0.01, 0.01, 0.01, 0.01) == 0.0
