"""Conexión en vivo: qué recibe cada página y que al irse no deja nada en marcha."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI

from tests.characterization.page_cases import MAIN, _set_series
from tests.characterization.service_cases import signal
from tests.fakes.broker import Reply
from tests.fakes.page import ServicePage, make_settings
from tests.fakes.web import PageSocket, browser, serving
from tests.integration.test_api_orders import ACCEPT, LOST

type Scenario = Callable[[ServicePage, FastAPI], Awaitable[None]]


def run(folder: Path, scenario: Scenario) -> None:
    """Al acabar no debe quedar ninguna tarea."""

    async def main() -> None:
        page = ServicePage(folder)
        _set_series(page.broker, m5=60)
        async with serving(page.services, make_settings(folder)) as app:
            await scenario(page, app)
        await asyncio.sleep(0.01)
        assert asyncio.all_tasks() == {asyncio.current_task()}
        assert cast(Any, page.services.feed)._subscriptions == set()

    asyncio.run(main())


def test_first_the_history_then_the_state(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, app: FastAPI) -> None:
        async with PageSocket(app) as socket:
            await page.services.feed.publish()
            history, state = await socket.waiting()
            assert (history["type"], history["mode"], history["symbol_key"]) == ("history", "operar", MAIN)
            assert state["type"] == "update"
            await page.services.feed.publish()
            assert await socket.waiting() == []

    run(tmp_path, scenario)


def test_an_order_in_doubt_is_shown(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, app: FastAPI) -> None:
        page.set_signals(MAIN, [signal(1), signal(2)])
        page.broker.replies = [Reply(LOST, executes=True)]
        async with PageSocket(app) as socket, browser(app) as client:
            await client.post(ACCEPT)
            await page.services.feed.publish()
            _, state = await socket.waiting()
            shown = {item["id"]: (item["in_doubt"], bool(item["note"])) for item in state["signals"]}
            assert shown == {signal(1)["id"]: (True, True), signal(2)["id"]: (False, False)}

    run(tmp_path, scenario)


def test_a_page_that_leaves_is_forgotten(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, app: FastAPI) -> None:
        async with PageSocket(app) as first, PageSocket(app) as second:
            first.leave()
            await asyncio.wait_for(first.task, 1)  # aunque no haya nada que enviarle
            await page.services.feed.publish()
            assert len(await second.waiting()) == 2
            assert await first.waiting(0) == []

    run(tmp_path, scenario)


def test_a_slow_page_does_not_delay_the_others(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, app: FastAPI) -> None:
        async with PageSocket(app) as slow, PageSocket(app) as other:
            slow.reading.clear()
            for enabled in (True, False, True):
                page.services.agents.set_enabled("auto", enabled)
                await page.services.feed.publish()
                received = await other.waiting()
                assert received[-1]["auto_agent"]["enabled"] is enabled
            slow.reading.set()
            received = await slow.waiting()
            assert [message["type"] for message in received] == ["history", "update"]  # lo de en medio se junta
            assert received[-1]["auto_agent"]["enabled"] is True

    run(tmp_path, scenario)


def test_a_page_that_hangs_can_leave(tmp_path: Path) -> None:
    """Se va con un envío a medias, que nunca terminará."""

    async def scenario(page: ServicePage, app: FastAPI) -> None:
        async with PageSocket(app) as socket:
            socket.reading.clear()
            await page.services.feed.publish()
            await asyncio.sleep(0.01)
            socket.leave()
            await asyncio.wait_for(socket.task, 1)

    run(tmp_path, scenario)
