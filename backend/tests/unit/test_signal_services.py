"""Señales, agentes y bucle de fondo: lo que no puede compararse con el original."""

import asyncio
import json
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from app.services.agent_service import AgentRules
from app.services.errors import NotAllowedError
from tests.characterization.service_cases import signal, zone_signal
from tests.fakes.broker import Reply
from tests.fakes.desk import ServiceDesk
from tests.fakes.market import START

ID = signal()["id"]


def run(work: Coroutine[Any, Any, Any]) -> Any:
    return asyncio.run(work)


def executed(number: int, ticket: int) -> dict[str, Any]:
    return signal(number, status="accepted", ticket=ticket, lot=0.03, parts=[0.01, 0.01, 0.01], open_time=START)


def test_an_open_trade_cannot_be_dismissed(tmp_path: Path) -> None:
    desk = ServiceDesk(tmp_path, [executed(1, 7)])
    with pytest.raises(NotAllowedError, match="sigue abierta en MetaTrader"):
        desk.book.decide(ID, "dismiss")


@pytest.mark.parametrize("setup", ["scalp", "nyopen", "eumorning"])
def test_retired_strategies_are_still_managed(tmp_path: Path, setup: str) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal(setup=setup, timeframe="M5")])
        signal_id = desk.signal.id
        await desk.accept(signal_id)
        desk.broker.price(2655.5)
        await desk.cycle()
        assert [order[0] for order in desk.broker.orders] == ["open", "close", "modify"]
        await desk.close(signal_id)
        assert desk.signal.outcome == "closed"

    run(scenario())


def test_new_fields_are_only_written_when_needed(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        await desk.accept(ID)
        (stored,) = json.loads(desk.paths.signals("XAUUSD").read_text(encoding="utf-8"))
        assert not {"opening", "partial", "stop_pending"} & set(stored)

    run(scenario())


def test_auto_agent_limits(tmp_path: Path) -> None:
    async def scenario(rules: AgentRules, *signals: dict[str, Any]) -> int:
        desk = ServiceDesk(tmp_path, list(signals), auto=True, rules=rules)
        desk.set_verdicts({("pullback", "M15"): "sin confirmar"})
        await desk.cycle()
        return len(desk.broker.orders)

    limits = AgentRules(gate=None, min_probability=0.5, min_samples=30)
    assert run(scenario(limits, signal(probability=0.55, samples=80))) == 1
    assert run(scenario(limits, signal(probability=0.5, samples=80))) == 0
    assert run(scenario(limits, signal(probability=0.55, samples=29))) == 0
    assert run(scenario(AgentRules(gate="no_perdedora"), signal())) == 1
    assert run(scenario(AgentRules(gate="rentable"), signal())) == 0


def test_agent_settings_survive_a_restart(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        await desk.set_agent("patterns", False)
        await desk.close_at_all(2)
        desk.restart()
        assert (desk.book.patterns_on, desk.book.close_at) == (False, 2)
        with pytest.raises(NotAllowedError):
            await desk.close_at_all(4)

    run(scenario())


def test_lot_is_checked_and_saved(tmp_path: Path) -> None:
    desk = ServiceDesk(tmp_path, [])
    with pytest.raises(ValueError, match="entre"):
        desk.set_lot(0.001)
    desk.set_lot(0.07)
    desk.restart()
    assert desk.book.lot == 0.07


def test_one_failing_step_does_not_stop_the_others(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(*_: object) -> None:
        raise RuntimeError("fallo")

    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal()])
        await desk.accept(ID)
        monkeypatch.setattr(desk.broker, "bars", broken)
        monkeypatch.setattr(desk.agents, "run", broken)
        desk.broker.price(2655.5)
        await desk.cycle()
        assert [order[0] for order in desk.broker.orders] == ["open", "close", "modify"]

    run(scenario())


def test_cycle_survives_a_lost_connection(tmp_path: Path) -> None:
    async def scenario() -> None:
        desk = ServiceDesk(tmp_path, [signal(), zone_signal(2)])
        await desk.accept(ID)
        desk.broker.responds = False
        await desk.cycle()
        desk.broker.responds = True
        desk.broker.replies = [Reply()]
        desk.broker.price(2655.5)
        await desk.cycle()
        assert desk.book.get(ID).stage == 1

    run(scenario())
