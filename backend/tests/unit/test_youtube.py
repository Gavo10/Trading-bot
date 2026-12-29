"""Las estrategias de YouTube: sus entradas, su hora de cierre, sus símbolos y su agente."""

from dataclasses import replace
from datetime import UTC, datetime

from app.domain import exits, youtube
from app.domain.models import AGENT_NAMES, Bar, Setup, Signal
from app.services.agent_service import AgentService

# 14/01/2026, horario de invierno. Con `offset=0` el servidor va en UTC: las 9:30 de Nueva York son las 14:30.
OPEN = int(datetime(2026, 1, 14, 14, 30, tzinfo=UTC).timestamp())
STEP = 300


def m5(rows: list[tuple[float, float, float, float]]) -> list[Bar]:
    return [Bar(OPEN + k * STEP, *row) for k, row in enumerate(rows)]


def find(setup: str, bars: list[Bar]) -> dict[int, object]:
    return dict(youtube.BY_SETUP[setup].find(youtube.Columns(bars, 0.01, offset=0)))


# La caja de las 9:30 va de 99 a 101; a las 9:45 cierra fuera por arriba, a las 9:50 vuelve a tocarla y a las 9:55 una
# vela alcista envuelve a la bajista de antes.
BOX = [
    (100.0, 101.0, 99.5, 100.5),
    (100.5, 100.8, 99.0, 99.4),
    (99.4, 100.6, 99.2, 100.4),
    (100.4, 101.6, 100.3, 101.5),
    (101.6, 101.7, 100.8, 101.0),
    (100.9, 102.1, 100.8, 102.0),
    (102.0, 102.4, 101.8, 102.2),
]


def test_box_enters_on_the_engulfing_candle_after_the_retest() -> None:
    found = find("caja", m5(BOX))
    assert list(found) == [5]
    setup = found[5]
    assert setup == Setup("caja", "long", 102.0, 100.0, (104.0,))  # SL en la mitad y TP del tamaño de la caja


def test_box_skips_the_day_that_closes_on_the_other_side() -> None:
    rows = [*BOX[:4], (101.4, 101.5, 98.0, 98.5), *BOX[5:]]  # tras romper por arriba, cierra bajo la caja
    assert find("caja", m5(rows)) == {}


def test_opening_range_enters_on_the_retest_that_closes_outside() -> None:
    rows = [(100.0, 101.0, 99.0, 100.5), (100.5, 101.6, 100.4, 101.5), (101.5, 101.6, 100.9, 101.3)]
    found = find("apertura935", m5(rows))
    assert found == {2: Setup("apertura935", "long", 101.3, 100.0, (101.3 + 2 * 1.3,))}


def test_new_york_open_strategies_close_at_four() -> None:
    four = int(datetime(2026, 1, 14, 21, tzinfo=UTC).timestamp())
    assert youtube.deadline("caja", OPEN + 5 * STEP, offset=0) == four
    assert youtube.deadline("apertura935", OPEN, offset=0) == four
    assert youtube.deadline("ema_pullback", OPEN, offset=0) is None


def test_each_strategy_only_trades_its_symbols() -> None:
    assert [s.setup for s in youtube.for_symbol("XAUUSD+")] == ["caja", "apertura935", "rsi_soporte", "ema_pullback"]
    assert [s.setup for s in youtube.for_symbol("BTCUSD")] == ["ema_pivotes"]
    assert youtube.for_symbol("EURUSD") == []
    assert [s.setup for s in youtube.for_symbol("XAUUSD", "H1")] == ["rsi_soporte"]


def test_they_are_agents_with_one_target_and_no_partials() -> None:
    for strategy in youtube.STRATEGIES:
        assert strategy.agent in AGENT_NAMES
        assert exits.whole_until_last(strategy.setup)
        assert exits.shares_of(strategy.setup, 0.03, 0.01, 0.01, 1) == [1.0]


def test_several_can_be_open_at_once() -> None:
    signal = Signal(
        id="M5-1-ema_pullback-long",
        symbol="XAUUSD",
        timeframe="M5",
        setup="ema_pullback",
        setup_name="EMA 50 y pullback",
        side="long",
        bar_time=OPEN,
        entry=100.0,
        sl=99.0,
        tp=102.0,
        tps=(102.0,),
    )

    class Book:
        symbol = "XAUUSD"

        @staticmethod
        def open_signals() -> list[Signal]:
            return [replace(signal, id="otra")]

        @staticmethod
        def doubtful() -> list[Signal]:
            return []

    assert AgentService._strategy_busy(Book(), signal) is None  # type: ignore[arg-type]
