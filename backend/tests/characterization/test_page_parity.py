"""Telegram, historial, velas sueltas, backtest y avisos: lo mismo que el original, salvo lo corregido."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from tests.characterization import cases, page_cases, reference
from tests.characterization.generate_page_reference import NAME, play
from tests.characterization.page_cases import CASES
from tests.fakes.page import ServicePage


@pytest.fixture(scope="module")
def expected() -> Any:
    return reference.load(NAME, page_cases.REFERENCES_DIR)["cases"]


def run(folder: Path, name: str) -> Any:
    return without_ict(reference.normalize(asyncio.run(play(ServicePage(folder), name))))


def without_ict(value: Any) -> Any:
    """El backtest de ICT del oro y los de YouTube no existen en el original."""
    if isinstance(value, dict):
        return {key: without_ict(item) for key, item in value.items()}
    if isinstance(value, list):
        return [
            without_ict(item)
            for item in value
            if not (isinstance(item, dict) and item.get("setup") in cases.NEW_SETUPS)
        ]
    return value


@pytest.mark.parametrize("name", CASES)
def test_same_decisions_and_answers(tmp_path: Path, expected: Any, name: str) -> None:
    assert reference.differences(expected[name], run(tmp_path, name)) == []


def opened(steps: list[dict[str, Any]]) -> int:
    return sum(order[0] == "open_at" for step in steps for order in step.get("orders", ()))


def test_editing_a_completed_notice_does_not_open_again(tmp_path: Path, expected: Any) -> None:
    name = "aviso editado tarde"
    assert (opened(expected[name]), opened(run(tmp_path, name))) == (2, 1)


def test_an_order_with_lost_answer_is_managed(tmp_path: Path, expected: Any) -> None:
    """El original la da por omitida y nadie sube el SL de la posición que quedó abierta."""
    name = "respuesta perdida al abrir"
    assert [step["orders"][0][0] for step in expected[name] if "orders" in step] == ["open_at"]
    assert [step["orders"][0][0] for step in run(tmp_path, name) if "orders" in step] == ["open_at", "modify"]
