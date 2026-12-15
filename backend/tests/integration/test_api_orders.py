"""Órdenes pedidas por HTTP: cada una se envía una sola vez y su respuesta dice qué pasó."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient

from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError, OrderRejectedError
from tests.characterization.page_cases import BUY, MAIN, key
from tests.characterization.service_cases import signal
from tests.fakes.broker import Reply
from tests.fakes.page import ServicePage, make_settings
from tests.fakes.web import HOST, ORIGIN, browser, serving

ID = signal(1)["id"]
ACCEPT, CLOSE = f"/api/signals/{ID}/accept", f"/api/signals/{ID}/close"
LOST = OrderOutcomeUnknownError("MetaTrader no respondió a tiempo.")

type Scenario = Callable[[ServicePage, AsyncClient], Awaitable[None]]


def run(folder: Path, scenario: Scenario) -> None:
    async def main() -> None:
        page = ServicePage(folder)
        page.set_signals(MAIN, [signal(1)])
        async with serving(page.services, make_settings(folder)) as app, browser(app) as client:
            await scenario(page, client)

    asyncio.run(main())


async def until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(2):
        while not condition():
            await asyncio.sleep(0)


def names(page: ServicePage) -> list[object]:
    return [order[0] for order in page.broker.orders]


def test_a_double_click_sends_one_order(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, client: AsyncClient) -> None:
        for path, order in ((ACCEPT, "open"), (CLOSE, "close")):
            page.broker.orders.clear()
            answers = await asyncio.gather(*(client.post(path) for _ in range(3)))
            assert sorted(answer.status_code for answer in answers) == [200, 409, 409]
            assert names(page) == [order]

    run(tmp_path, scenario)


def test_closing_everything_twice_sends_each_order_once(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, client: AsyncClient) -> None:
        page.broker.add_external(901)
        await client.post(ACCEPT)
        await page.message(1, BUY)
        page.broker.orders.clear()
        close_all = [client.post("/api/close-trades", json={"which": "all"}) for _ in range(2)]
        telegram = client.post(f"/api/telegram/{key(1)}/close")
        answers = await asyncio.gather(*close_all, telegram)
        assert [answer.status_code for answer in answers[:2]] == [200, 200]
        tickets = [order[1] for order in page.broker.orders]
        assert len(tickets) == len(set(tickets)) == 3

    run(tmp_path, scenario)


def test_a_closed_position_disappears_even_with_another_order_in_progress(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, client: AsyncClient) -> None:
        page.broker.add_external(901)
        page.set_external({901: None})
        first = page.broker.gate = asyncio.Event()
        closing = asyncio.create_task(client.post("/api/positions/901/close"))
        await until(lambda: len(page.broker.orders) == 1)
        accepting = asyncio.create_task(client.post(ACCEPT))
        await asyncio.sleep(0.01)  # espera su turno
        second = page.broker.gate = asyncio.Event()
        first.set()
        assert 901 not in [position["ticket"] for position in (await closing).json()["positions"]]
        assert names(page) == ["close", "open"]
        second.set()
        assert (await accepting).status_code == 200

    run(tmp_path, scenario)


async def post_and_hang_up(app: Any, path: str, sent: Callable[[], bool]) -> None:
    """Como uvicorn cuando el navegador corta: avisa con `http.disconnect` y cancela la petición."""
    scope = {
        **{"type": "http", "method": "POST", "path": path, "raw_path": path.encode(), "query_string": b""},
        **{"root_path": "", "scheme": "http", "http_version": "1.1"},
        "headers": [(b"host", HOST.encode()), (b"origin", ORIGIN.encode())],
    }
    messages = [{"type": "http.request", "body": b"", "more_body": False}]

    async def receive() -> dict[str, Any]:
        return messages.pop() if messages else {"type": "http.disconnect"}

    async def send(_: object) -> None: ...

    request = asyncio.create_task(app(scope, receive, send))
    await until(sent)
    request.cancel()
    await asyncio.wait([request])


def test_hanging_up_does_not_lose_the_order(tmp_path: Path) -> None:
    async def main() -> None:
        page = ServicePage(tmp_path)
        page.set_signals(MAIN, [signal(1)])
        page.broker.gate = asyncio.Event()
        async with serving(page.services, make_settings(tmp_path)) as app, browser(app) as client:
            await post_and_hang_up(app, ACCEPT, lambda: bool(page.broker.orders))
            again = asyncio.create_task(client.post(ACCEPT))
            await asyncio.sleep(0.01)
            page.broker.gate.set()
            assert (await again).status_code == 409
            await page.services.orders.finish()
            (opened,) = page.services.books[MAIN].executed()
            assert (opened.status, opened.ticket, names(page)) == ("accepted", 101, ["open"])

    asyncio.run(main())


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (OrderRejectedError("MetaTrader rechazó la orden: No money (código 10019)."), 409),
        (BrokerConnectionError("MetaTrader 5 no responde."), 503),
        (LOST, 504),
    ],
)
def test_failed_orders_are_explained(tmp_path: Path, error: Exception, status: int) -> None:
    async def scenario(page: ServicePage, client: AsyncClient) -> None:
        page.broker.replies = [Reply(error)]
        answer = await client.post(ACCEPT)
        assert (answer.status_code, answer.json()) == (status, {"detail": str(error)})

    run(tmp_path, scenario)


def test_an_order_in_doubt_cannot_be_repeated(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, client: AsyncClient) -> None:
        page.broker.replies = [Reply(LOST, executes=True)]
        assert (await client.post(ACCEPT)).status_code == 504
        for action in ("accept", "reject"):
            assert (await client.post(f"/api/signals/{ID}/{action}")).status_code == 409
        assert names(page) == ["open"]

    run(tmp_path, scenario)


def test_an_unexpected_error_is_explained_too(tmp_path: Path) -> None:
    async def scenario(page: ServicePage, client: AsyncClient) -> None:
        page.broker.replies = [Reply(RuntimeError("algo interno"))]
        answer = await client.post(ACCEPT)
        assert answer.status_code == 500
        assert "comprueba en MetaTrader" in answer.json()["detail"]
        assert "interno" not in answer.text

    run(tmp_path, scenario)
