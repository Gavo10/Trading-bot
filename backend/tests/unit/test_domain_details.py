"""Detalles del dominio que las referencias no cubren."""

import pytest

from app.domain import indicators, patterns, zones
from app.domain.models import Bar
from app.domain.telegram_parser import Announcement, TelegramSignal, parse


def test_setup_name_includes_timeframe() -> None:
    assert [zones.setup_name(kind, "H4") for kind in zones.SETUPS] == ["Order Block H4", "FVG H4"]


def test_signal_keeps_channel_number() -> None:
    signal = parse("7. GOLD SELL SETUP\nGold Sell Zone 2710 - 2714\nSL 2719\nTP1 2705")

    assert isinstance(signal, TelegramSignal)
    assert signal.setup_no == 7


def test_long_comment_about_a_zone_is_not_an_announcement() -> None:
    comment = "Gold Sell Zone " + "hoy hablamos de la sesión " * 10

    assert parse("Gold Sell Zone") == Announcement("short")
    assert parse(comment) is None


def test_zone_wider_than_five_percent_is_ignored() -> None:
    signal = parse("GOLD BUY ZONE 2600 - 2750\nSL 2590\nTP1 2700")

    assert isinstance(signal, TelegramSignal)
    assert signal.zone is None
    assert signal.fixes == ("zona ignorada (2600-2750, parece una errata)",)


def test_spread_exactly_at_the_limit_is_affordable() -> None:
    assert patterns.affordable(1.0, 10.0)
    assert not patterns.affordable(1.001, 10.0)


@pytest.mark.parametrize("count", [0, 1, 13])
def test_indicators_wait_for_enough_bars(count: int) -> None:
    bars = [Bar(time=k * 60, open=1.0, high=2.0, low=0.5, close=1.5) for k in range(count)]

    assert indicators.atr(bars, 14) == [None] * count
    assert indicators.rsi([b.close for b in bars], 14) == [None] * count
    assert len(indicators.adx(bars, 14)) == count
