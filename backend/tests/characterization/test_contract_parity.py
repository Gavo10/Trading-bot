"""Las rutas y los mensajes de `/ws`: lo mismo que recibía la página del original, salvo lo que dice DIFFERENCES."""

import asyncio
from collections.abc import Mapping
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any, cast

import pytest

from app.services.backtest_service import FibonacciStudy
from tests.characterization import contract_cases as cases
from tests.characterization import reference
from tests.characterization.generate_contract_reference import NAME, play
from tests.characterization.page_cases import MAIN
from tests.fakes.page import ServicePage, make_settings
from tests.fakes.web import PageSocket, browser, serving

DIFFERENCES: dict[str, list[str]] = {
    # El original repite los dos «falta» aunque no cambien. El resto: el botón TP del símbolo también mueve las de
    # Telegram (el original no), así que envía una orden más y la de Telegram queda en TP2.
    "datos en vivo": [
        "$[6].messages[0].telegram: falta",
        "$[7].orders: sobra",
        "$[8].messages[0].signals: falta",
        "$[8].messages[0].telegram: sobra",
        "$[13].messages[1].telegram.items[0].close_at: 2 en vez de None",
    ],
}
NEW_FIELDS = ("in_doubt", "ict_agent", "strategy_agents")  # los agentes de ICT y de YouTube no existen en el original


@pytest.fixture(scope="module")
def expected() -> Any:
    return reference.load(NAME, cases.REFERENCES_DIR)["cases"]


class ServiceContract(ServicePage):
    """Cumple `contract_cases.ContractDesk`. Cada lectura de la página es una vuelta de los bucles de fondo."""

    def __init__(self, folder: Path) -> None:
        super().__init__(folder)
        self._folder = folder
        self._open = AsyncExitStack()

    async def play(self, name: str) -> Any:
        async with self._open:
            self._app = await self._open.enter_async_context(serving(self.services, make_settings(self._folder)))
            return reference.normalize(await play(self, name))

    async def request(
        self, method: str, path: str, body: Any = None, headers: Mapping[str, str] | None = None
    ) -> tuple[int, Any]:
        async with browser(self._app, headers) as client:
            response = await client.request(method, path, json=body)
        return response.status_code, response.json()

    async def open_socket(self, query: str) -> None:
        self._socket = await self._open.enter_async_context(PageSocket(self._app, query))

    async def messages(self) -> list[dict[str, Any]]:
        await self.services.connection.check()
        await self.services.feed.publish()
        return await self._socket.waiting()

    def set_analysis(self) -> None:
        page, backtests = cast(Any, self.services.page), cast(Any, self.services.backtests)
        scanner = page._scanners[MAIN]
        for name, value in cases.ANALYSIS.items():
            setattr(scanner, name, value)
        backtests._results = {MAIN: {("rsi", "M15"): cases.STRATEGY}}
        backtests._channels, backtests.profile = {"PULSE": cases.STRATEGY}, cases.PROFILE
        backtests.study = FibonacciStudy(cast(Any, {"M15": cases.STUDY}), 5)


def without_new_fields(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: without_new_fields(item) for key, item in value.items() if key not in NEW_FIELDS}
    return [without_new_fields(item) for item in value] if isinstance(value, list) else value


def run(folder: Path, name: str) -> Any:
    return asyncio.run(ServiceContract(folder).play(name))


@pytest.mark.parametrize("name", cases.CASES)
def test_same_answers_and_messages(tmp_path: Path, expected: Any, name: str) -> None:
    found = reference.differences(expected[name], without_new_fields(run(tmp_path, name)))
    assert found == DIFFERENCES.get(name, [])


def test_another_web_cannot_send_orders(tmp_path: Path, expected: Any) -> None:
    """El original acepta la señal y abre la operación."""
    name = "petición de otra web"
    assert [(step["status"], len(step.get("orders", ()))) for step in expected[name]] == [(200, 1), (200, 0)]
    assert [(step["status"], len(step.get("orders", ()))) for step in run(tmp_path, name)] == [(403, 0), (403, 0)]


def test_an_unknown_outcome_is_not_a_rejection(tmp_path: Path, expected: Any) -> None:
    name = "resultado desconocido"
    assert [step["status"] for step in expected[name]] == [409]
    (answer,) = run(tmp_path, name)
    assert answer["status"] == 504
    assert "MetaTrader" in answer["body"]["detail"]
