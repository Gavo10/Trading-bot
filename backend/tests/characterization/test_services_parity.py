"""Los servicios deciden y envían lo mismo que el original (ver `generate_services_reference`), salvo lo corregido."""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from app.domain import youtube
from tests.characterization import reference, service_cases
from tests.characterization.generate_services_reference import NAME, play
from tests.characterization.service_cases import CASES, FIXED
from tests.fakes.desk import ServiceDesk

CLOSE_THEN_RETRY = ["close", "modify", "modify"]


@pytest.fixture(autouse=True)
def without_youtube(monkeypatch: pytest.MonkeyPatch) -> None:
    """Las estrategias de YouTube no existen en el original: sus señales cambiarían todas las velas."""
    monkeypatch.setattr(youtube, "STRATEGIES", ())


@pytest.fixture(scope="module")
def expected() -> Any:
    return reference.load(NAME, service_cases.REFERENCES_DIR)["cases"]


def run(folder: Path, name: str) -> Any:
    case = (CASES | FIXED)[name]
    return reference.normalize(asyncio.run(play(ServiceDesk(folder, case.signals, auto=case.auto), case)))


@pytest.mark.parametrize("name", CASES)
def test_same_decisions_and_orders(tmp_path: Path, expected: Any, name: str) -> None:
    assert reference.differences(expected[name], run(tmp_path, name)) == []


def orders(steps: list[dict[str, Any]]) -> list[Any]:
    return [order[0] for step in steps for order in step.get("orders", ())]


@pytest.mark.parametrize(
    ("name", "original", "corrected"),
    [
        ("sl rechazado tras el parcial", ["open", "close", "modify", "close", "modify"], ["open", *CLOSE_THEN_RETRY]),
        ("respuesta perdida en el parcial", ["open", "close", "close", "modify"], ["open", "close", "modify"]),
        ("respuesta perdida al abrir", ["open", "open"], ["open"]),
        ("petición cancelada al abrir", ["open", "open"], ["open"]),
    ],
)
def test_original_repeats_orders_and_this_does_not(
    tmp_path: Path, expected: Any, name: str, original: list[str], corrected: list[str]
) -> None:
    assert orders(expected[name]) == original
    assert orders(run(tmp_path, name)) == corrected


def test_references_cover_the_rules(expected: Any) -> None:
    live = expected["oro en vivo"]
    changes = [change for step in live for change in step.get("changes", {}).values()]
    agents = {change["agent"] for change in changes if change.get("ticket")}
    created = {change["setup"] for change in changes if "setup" in change}

    assert agents == {"zones", "auto"}
    assert created == {"pullback", "rsi", "breakout", "ob", "fvg"}
    assert {c["outcome"] for c in changes if c.get("outcome")} >= {"won", "lost"}
    assert {"close", "modify", "open"} == set(orders(live))
