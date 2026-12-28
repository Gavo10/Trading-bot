"""ICT del oro: sus entradas, su salida sin parciales ni trailing, su backtest y su agente."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain import backtest, exits, ict
from app.domain.models import Bar
from app.services.agent_service import AgentRules
from tests.characterization.service_cases import signal
from tests.fakes.desk import ServiceDesk

# 10/06/2026, horario de verano: el servidor de Vantage va 7 horas por delante de Nueva York.
NOON_NY = int(datetime(2026, 6, 10, 12, tzinfo=UTC).timestamp()) + 7 * 3600
SESSION = NOON_NY + 8 * 3600  # las 20:00 de Nueva York, en hora del servidor

# Desde las 20:00: rompe el mínimo de M15 (97.9) en la quinta vela, hace su mínimo (97.2), cierra sobre el máximo de M1
# anterior (100.5) en la novena y vuelve a la apertura del order block (99.1, la última vela bajista) en la undécima.
SESSION_BARS = [
    (100.0, 100.1, 99.0, 99.2),
    (99.2, 99.8, 98.9, 99.6),
    (99.6, 100.5, 99.5, 100.3),
    (100.3, 100.4, 99.0, 99.1),
    (99.1, 99.3, 97.5, 97.7),
    (97.7, 98.0, 97.2, 97.9),
    (97.9, 98.6, 97.8, 98.5),
    (98.5, 100.2, 98.4, 100.1),
    (100.1, 100.9, 100.0, 100.8),
    (100.8, 101.0, 100.2, 100.4),
    (100.4, 100.5, 99.0, 99.3),
    (99.3, 99.6, 99.2, 99.5),
]


def day_bars(session: list[tuple[float, float, float, float]] = SESSION_BARS) -> list[Bar]:
    """De 12:00 a 20:00 en zigzag (máximos de M15 en 102.1 y mínimos en 97.9) y luego `session`."""
    bars = []
    for minute in range(8 * 60):
        center = 100.0 + 2 * (0, 1, 0, -1)[minute // 15 % 4]
        bars.append(Bar(NOON_NY + minute * 60, center, center + 0.1, center - 0.1, center))
    bars += [Bar(SESSION + k * 60, *prices) for k, prices in enumerate(session)]
    return bars


def mirrored(bars: list[Bar]) -> list[Bar]:
    return [Bar(b.time, 200 - b.open, 200 - b.low, 200 - b.high, 200 - b.close) for b in bars]


def test_buys_the_return_to_the_order_block_after_sweeping_the_low() -> None:
    bars = day_bars()
    ((i, (setup,)),) = ict.entries(bars, 0.01).items()
    assert bars[i].time == SESSION + 10 * 60
    assert (setup.setup, setup.side, setup.entry, setup.sl) == ("ict", "long", 99.3, 97.2)
    assert setup.tps == pytest.approx((101.4, 103.5))


def test_sweeping_the_high_sells() -> None:
    ((_, (setup,)),) = ict.entries(mirrored(day_bars()), 0.01).items()
    assert setup.side == "short"
    assert (setup.entry, setup.sl) == pytest.approx((100.7, 102.8))
    assert setup.tps == pytest.approx((98.6, 96.5))


def test_no_trade_if_the_sweep_extreme_is_lost_first() -> None:
    session = list(SESSION_BARS)
    session[9] = (100.8, 101.0, 97.0, 97.1)
    assert ict.entries(day_bars(session), 0.01) == {}


def test_only_during_the_session() -> None:
    shifted = [Bar(b.time + 3 * 3600, b.open, b.high, b.low, b.close) for b in day_bars()]
    assert ict.entries(shifted, 0.01) == {}


def test_only_gold() -> None:
    assert (ict.applies("XAUUSD+"), ict.applies("EURUSD"), ict.applies("BTCUSD")) == (True, False, False)


def test_whole_position_until_the_last_target() -> None:
    assert exits.whole_until_last("ict")
    assert not exits.whole_until_last("pullback")
    assert exits.shares_of("ict", 0.03, 0.01, 0.01, 2) == [0.0, 1.0]
    assert exits.shares_of("pullback", 0.02, 0.01, 0.01, 2) == [0.5, 0.5]


def test_backtest_uses_break_even_and_two_r() -> None:
    bars = day_bars() + [Bar(SESSION + (12 + k) * 60, 99.5, 104.0, 99.4, 103.8) for k in range(3)]
    result = backtest.run_ict(bars, 0.01, 100.0, 0.01)
    assert (result["setup"], result["tf"], result["trades"]) == ("ict", "M1", 1)
    assert result["total"] == pytest.approx((103.5 - 99.3) * 100.0 * 0.01)


def test_its_agent_only_opens_its_signals_without_partials(tmp_path: Path) -> None:
    async def scenario() -> None:
        signals = [signal(1, setup="ict", timeframe="M1"), signal(2)]
        desk = ServiceDesk(tmp_path, signals, rules=AgentRules(gate=None))
        desk.paths.agents.write_text(json.dumps({"ict": True}), encoding="utf-8")
        desk.restart()
        await desk.cycle()
        assert [order[0] for order in desk.broker.orders] == ["open"]
        opened = desk.book.get(signals[0]["id"])
        assert (opened.agent, opened.parts) == ("ict", (0.0, 0.0, 0.03))

    asyncio.run(scenario())
