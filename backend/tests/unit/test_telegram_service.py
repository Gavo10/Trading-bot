"""Operaciones de Telegram: una señal abre como mucho una orden, y ninguna queda sin seguir."""

import asyncio
import json
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from app.domain.lifecycle import DOUBT_SECONDS
from app.domain.models import TelegramTrade
from app.repositories.broker.errors import BrokerConnectionError, OrderOutcomeUnknownError, OrderRejectedError
from app.services.errors import NotAllowedError
from tests.characterization.page_cases import BUY, NOTICE, SELL, key
from tests.characterization.service_cases import NOW
from tests.fakes.broker import Reply
from tests.fakes.market import GOLD, START
from tests.fakes.page import ServicePage

LOST = OrderOutcomeUnknownError("sin respuesta")
OPEN = ("open_at", "XAUUSD+", "long", 0.03, 2640.0, 2665.0, "tg PULSE", 2655.0)


def run(work: Coroutine[Any, Any, Any]) -> Any:
    return asyncio.run(work)


def trade(page: ServicePage, number: int = 1) -> TelegramTrade:
    found: TelegramTrade = page.telegram.get(key(number))
    return found


# ---------- Duplicados ----------


def test_the_same_message_at_once_opens_one_order(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await asyncio.gather(*(page.message(1, BUY) for _ in range(3)))
        page.restart()
        await page.message(1, BUY)
        await page.message(1, BUY.replace("2665", "2670"))
        assert page.broker.orders == [OPEN]
        assert trade(page).ticket == 101

    run(scenario())


def test_two_signals_at_once_open_one_order_each(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await asyncio.gather(page.message(1, BUY), page.message(2, SELL))
        assert [order[2] for order in page.broker.orders] == ["long", "short"]
        assert {trade(page, 1).ticket, trade(page, 2).ticket} == {101, 102}

    run(scenario())


def test_a_signal_is_not_opened_twice_by_calling_again(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        with pytest.raises(NotAllowedError, match="ya se intentó abrir"):
            await page.services.orders.open_telegram(page.telegram, key(1))
        assert page.broker.orders == [OPEN]

    run(scenario())


# ---------- Orden en duda ----------


def test_the_attempt_is_on_disk_before_the_order_leaves(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.gate = asyncio.Event()
        task = asyncio.create_task(page.message(1, BUY))
        await asyncio.sleep(0.01)
        page.restart()  # como si el programa se hubiera cerrado aquí
        attempt = trade(page).opening
        assert attempt is not None
        assert attempt.since == START
        await page.message(1, BUY)
        page.broker.gate = None
        await page.cycle()
        assert (trade(page).status, trade(page).ticket, trade(page).opening) == ("open", 101, None)
        assert page.broker.orders == [OPEN]
        task.cancel()

    run(scenario())


def test_cancelling_does_not_lose_the_order(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.gate = asyncio.Event()
        task = asyncio.create_task(page.message(1, BUY))
        await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.wait([task])
        assert task.cancelled()
        page.broker.gate.set()
        await page.services.orders.finish()
        page.restart()
        assert (trade(page).status, trade(page).ticket) == ("open", 101)

    run(scenario())


@pytest.mark.parametrize("error", [LOST, RuntimeError("fallo inesperado")])
def test_lost_answer_of_an_order_that_entered(tmp_path: Path, error: Exception) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.replies = [Reply(error, executes=True)]
        try:
            await page.message(1, BUY)
        except RuntimeError:
            assert error is not LOST
        assert trade(page).opening is not None
        assert [t.id for t in page.telegram.visible()] == [key(1)]
        page.restart()
        await page.cycle()
        assert (trade(page).status, trade(page).ticket, trade(page).note) == ("open", 101, None)
        assert json.loads((page.folder / "registros" / "probabilidades.json").read_text())["101"]["basis"] == "telegram"
        assert page.broker.orders == [OPEN]

    run(scenario())


def test_order_that_enters_late_is_found(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.replies = [Reply(LOST)]
        await page.message(1, BUY)
        page.clock.now += DOUBT_SECONDS - 1
        await page.cycle()
        assert trade(page).status == "executing"
        page.broker.execute_late()
        page.clock.now += 5
        await page.cycle()
        assert (trade(page).status, trade(page).ticket) == ("open", 101)

    run(scenario())


def test_order_that_never_appears_is_skipped_without_resending(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.replies = [Reply(LOST)]
        await page.message(1, BUY)
        page.clock.now += DOUBT_SECONDS
        page.broker.responds = False
        await page.cycle()  # sin conexión no se puede dar por perdida
        assert trade(page).status == "executing"
        page.broker.responds = True
        await page.cycle()
        assert trade(page).status == "skipped"
        assert "no se envió otra" in (trade(page).reason or "")
        await page.message(1, BUY)
        assert page.broker.orders == [OPEN]

    run(scenario())


def test_executing_without_attempt_is_in_doubt_at_start(tmp_path: Path) -> None:
    """Como lo deja el original si se cierra al enviar la orden."""
    raw = {
        **{"id": key(1), "chat_id": 100, "channel": "FX KINGS - PULSE", "msg_id": 1, "posted": START - 5},
        **{"created": NOW, "status": "executing", "side": "long", "zone": [2646.0, 2650.0], "sl": 2640.0},
        **{"tps": [2655.0, 2665.0], "stage": 0},
    }
    (tmp_path / "telegram_senales.json").write_text(json.dumps([raw]), encoding="utf-8")

    async def scenario() -> None:
        page = ServicePage(tmp_path)
        assert trade(page).opening is not None
        fill = await page.broker.open_at_levels(GOLD.name, "long", 0.03, 2640.0, 2665.0, "tg PULSE")
        page.broker.orders.clear()
        await page.cycle()
        assert (trade(page).status, trade(page).ticket) == ("open", fill.ticket)
        assert page.broker.orders == []

    run(scenario())


def test_an_order_in_doubt_is_neither_resent_nor_dropped(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.replies = [Reply(LOST, executes=True)]
        await page.message(1, BUY)
        with pytest.raises(NotAllowedError):
            await page.services.orders.open_telegram(page.telegram, key(1))
        assert page.broker.orders == [OPEN]
        assert trade(page).status == "executing"  # sigue en duda
        await page.cycle()
        assert trade(page).ticket == 101

    run(scenario())


def test_another_signal_waits_while_one_is_in_doubt(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.replies = [Reply(LOST)]
        await page.message(1, BUY)
        await page.message(2, SELL)
        assert page.broker.orders == [OPEN]
        assert trade(page, 2).status == "skipped"
        assert "otra orden sin confirmar" in (trade(page, 2).reason or "")

    run(scenario())


def test_known_position_is_not_taken_as_the_lost_order(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        page.broker.replies = [Reply(LOST)]
        await page.message(2, BUY)
        await page.cycle()
        assert (trade(page, 1).ticket, trade(page, 2).ticket) == (101, None)
        assert trade(page, 2).status == "executing"

    run(scenario())


@pytest.mark.parametrize("error", [OrderRejectedError("No money"), BrokerConnectionError("sin conexión")])
def test_order_that_did_not_enter_is_skipped_with_its_reason(tmp_path: Path, error: Exception) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.replies = [Reply(error)]
        await page.message(1, BUY)
        assert (trade(page).status, trade(page).reason, trade(page).opening) == ("skipped", str(error), None)
        await page.message(2, BUY)  # no bloquea a la siguiente
        assert trade(page, 2).status == "open"

    run(scenario())


def test_nothing_is_sent_without_price(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        page.broker.responds = False
        await page.message(1, BUY)
        assert page.broker.orders == []
        assert "no hay precio" in (trade(page).reason or "")

    run(scenario())


# ---------- Seguimiento ----------


def test_stop_never_loosens_and_survives_a_restart(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        page.broker.price(2660.0)
        await page.cycle()
        page.restart()
        page.broker.price(2656.0)
        await page.cycle()
        assert page.broker.orders[1:] == [("modify", 101, 2655.0, 2665.0)]
        assert (trade(page).stage, trade(page).cur_sl) == (2, 2655.0)

    run(scenario())


def test_lost_stop_change_is_checked_in_the_position(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        page.broker.replies = [Reply(LOST, executes=True)]
        page.broker.price(2655.0)
        await page.cycle()
        assert (trade(page).stage, trade(page).note) == (1, None)

    run(scenario())


def test_a_failing_trade_does_not_stop_the_others(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        await page.message(2, BUY)
        page.broker.replies = [Reply(BrokerConnectionError("corte"))]
        page.broker.price(2655.0)
        await page.cycle()
        assert (trade(page, 1).stage, trade(page, 2).stage) == (0, 1)
        assert "No se pudo mover" in (trade(page, 1).note or "")

    run(scenario())


def test_card_comes_back_if_the_close_did_not_enter(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        page.telegram.mark_closing(key(1))
        assert page.telegram.visible() == []
        with pytest.raises(NotAllowedError):
            await page.close_telegram(key(1))
        page.restart()
        await page.cycle()
        assert [t.id for t in page.telegram.visible()] == [key(1)]

    run(scenario())


def test_group_close_registers_telegram_trades(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        result = await page.services.orders.close_group(GOLD, "all")
        assert result.closed == 1
        assert (trade(page).status, trade(page).outcome) == ("closed", "closed")

    run(scenario())


def test_telegram_positions_are_not_external(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        page.broker.add_external(900)
        monitor = page.services.monitor
        await monitor.refresh_external(page.services.books["XAUUSD"], force=True)
        assert [e.position.ticket for e in monitor.external["XAUUSD"]] == [900]

    run(scenario())


# ---------- Modos ----------


def test_trades_of_the_other_mode_are_left_alone(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, BUY)
        simulated = ServicePage(tmp_path, mode="simulado")
        stored = page.folder / "telegram_senales.json"
        (simulated.folder / stored.name).write_bytes(stored.read_bytes())  # copiado a mano de una carpeta a otra
        simulated.restart()
        assert simulated.telegram.open_trades() == []
        assert simulated.telegram.visible() == []
        with pytest.raises(NotAllowedError):
            await simulated.close_telegram(key(1))

    run(scenario())


# ---------- CSV ----------


def test_locked_csv_is_written_once_when_released(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.repositories import history_csv

    write, locked = history_csv._append, True

    def append(*args: Any) -> None:
        if locked:
            raise PermissionError("abierto en Excel")
        write(*args)

    monkeypatch.setattr(history_csv, "_append", append)

    async def scenario() -> None:
        nonlocal locked
        page = ServicePage(tmp_path)
        page.set_enabled(False)
        await page.message(1, BUY)
        await page.cycle()
        assert trade(page).logged is False
        locked = False
        await page.cycle()
        await page.cycle()
        assert [row[0] for row in await page.csv()] == [key(1)]
        page.restart()
        assert trade(page).logged is True

    run(scenario())


def test_notice_completed_by_another_message_is_not_listed(tmp_path: Path) -> None:
    async def scenario() -> None:
        page = ServicePage(tmp_path)
        await page.message(1, NOTICE)
        await page.message(2, BUY)
        page.clock.now += 3600
        await page.cycle()
        assert (trade(page, 1).status, [t.id for t in page.telegram.visible()]) == ("expired", [key(2)])
        assert await page.csv() == []

    run(scenario())
