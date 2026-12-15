"""Los módulos de `app.domain` con los nombres y los tipos del original, para pasarlos por los mismos casos.

Solo convierte entradas y salidas: ninguna regla puede vivir aquí.
"""

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, fields
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

from app.domain import (
    backtest,
    broker_time,
    exits,
    levels,
    models,
    odds,
    patterns,
    telegram_parser,
    telegram_profile,
    watch,
    zones,
)
from app.domain.models import Bar, ChannelSignal, PriceSeries, Setup, Side, Zone
from app.domain.results import Profile
from tests.characterization.candles import Candle
from tests.characterization.cases import Modules


def to_bars(candles: Iterable[Candle]) -> list[Bar]:
    return [Bar(**candle) for candle in candles]


def _with_bars(function: Callable[..., Any]) -> Callable[..., Any]:
    """La función con velas en diccionarios como primer argumento."""
    return lambda candles, *args: function(to_bars(candles), *args)


def _constants(module: ModuleType) -> dict[str, Any]:
    """Los parámetros propios del módulo, sin los tipos y constantes comunes que importa de `models`."""
    return {key: value for key, value in vars(module).items() if key.isupper() and key not in vars(models)}


# ---------- Señales y zonas ----------


def _old_setup(setup: Setup) -> SimpleNamespace:
    values = {field.name: getattr(setup, field.name) for field in fields(setup)}
    return SimpleNamespace(**{**values, "tp": setup.tp, "zone": asdict(setup.zone) if setup.zone else None})


def _outcome(side: Side, sl: float, tp: float, later: list[Candle], point: float) -> Any:
    return patterns.outcome(side, sl, tp, to_bars(later), point)


def _find_zones(
    candles: list[Candle],
    tf: str,
    since: int | None = None,
    fine: list[Candle] | None = None,
    min_checks: int = zones.MIN_CHECKS,
) -> list[dict[str, Any]]:
    found = zones.find_zones(to_bars(candles), tf, since, None if fine is None else to_bars(fine), min_checks)
    return [asdict(zone) for zone in found]


def _entries(
    candles: list[Candle], atr: list[float | None], found: list[dict[str, Any]], tf: str, point: float
) -> dict[int, list[SimpleNamespace]]:
    entries = zones.entries(to_bars(candles), atr, [Zone(**zone) for zone in found], tf, point)
    return {bar: [_old_setup(setup) for setup in setups] for bar, setups in entries.items()}


def _public(found: list[dict[str, Any]], since: int, digits: int) -> Any:
    return zones.public([Zone(**zone) for zone in found], since, digits)


# ---------- Niveles y salidas ----------


def _study_all(candles_by_tf: Mapping[str, list[Candle]], point: float) -> dict[str, Any]:
    return {"timeframes": levels.study_all({tf: to_bars(c) for tf, c in candles_by_tf.items()}, point)}


def _plan(side: Side, entry: float, atr: float) -> tuple[float, Sequence[float]]:
    ladder = exits.plan(side, entry, atr)
    return ladder.sl, ladder.tps


def _simulate(
    high: list[float],
    low: list[float],
    close: list[float],
    spread: list[float],
    start: int,
    side: Side,
    entry: float,
    sl: float,
    tps: list[float],
    shares: list[float],
    max_bars: int,
    trail: float | None = None,
) -> exits.TradeResult | None:
    prices = PriceSeries(list(range(len(close))), high, low, close, spread)
    return exits.simulate(prices, start, exits.Ladder(side, entry, sl, tps), shares, max_bars, trail)


def _targets(side: Side, entry: float, sl: float, tps: list[float], stage: int) -> tuple[float, float]:
    """El original lo repetía para Telegram; ahora sale de `exits`. `side` no influye."""
    return exits.stop_after(entry, sl, tps, stage), tps[-1]


# ---------- Backtest y Telegram ----------


def _one_at_a_time(trades: list[dict[str, int]]) -> list[dict[str, int]]:
    new = [backtest.Trade(0.0, "long", 0, False, trade["t_in"], trade["t_out"]) for trade in trades]
    return [{"t_in": trade.opened, "t_out": trade.closed} for trade in backtest.one_at_a_time(new)]


def _channel_signal(setup: dict[str, Any]) -> ChannelSignal:
    return ChannelSignal(
        utc=setup["utc"],
        side="long" if setup["side"] > 0 else "short",
        sl=setup["sl"],
        tps=tuple(setup["tps"]),
        zone=tuple(setup["zone"]) if "zone" in setup else None,
        channel=setup["channel"],
    )


def _old_channel_signal(signal: ChannelSignal) -> dict[str, Any]:
    return {**asdict(signal), "side": models.direction(signal.side), "tp1": signal.tps[0]}


def _run_telegram(setups: list[dict[str, Any]], candles: list[Candle], *args: Any) -> Any:
    return backtest.run_telegram([_channel_signal(s) for s in setups], to_bars(candles), *args)


def _build(setups: list[dict[str, Any]], m1: list[Candle], m5: list[Candle], m15: list[Candle], *args: Any) -> Profile:
    signals = [_channel_signal(s) for s in setups]
    return telegram_profile.build(signals, to_bars(m1), to_bars(m5), to_bars(m15), *args)


def _profile_indicators(m1: list[Candle], m5: list[Candle]) -> dict[str, Any]:
    found = telegram_profile.minute_indicators(to_bars(m1), to_bars(m5))
    values = {field.name: getattr(found, field.name) for field in fields(found)}
    return {**values, "prev_swing_low": found.swing_low, "prev_swing_high": found.swing_high}


def _setups_from_messages(path: Path) -> list[dict[str, Any]]:
    messages = json.loads(path.read_text(encoding="utf-8"))
    return [_old_channel_signal(s) for s in telegram_profile.signals_from_messages(messages)]


def _setups_from_book(items: list[Any]) -> list[dict[str, Any]]:
    return [_old_channel_signal(s) for s in telegram_profile.signals_from_book(items)]


def new_modules() -> Modules:
    return Modules(
        signals=SimpleNamespace(
            **_constants(patterns),
            compute_indicators=_with_bars(patterns.compute_indicators),
            scan=_with_bars(patterns.scan),
            outcome=_outcome,
            backtest=_with_bars(patterns.track_record),
        ),
        zones=SimpleNamespace(
            **_constants(zones),
            TF_SECONDS=models.TIMEFRAME_SECONDS,
            chart_bars=zones.chart_bars,
            source_bars=zones.source_bars,
            find_zones=_find_zones,
            entries=_entries,
            public=_public,
        ),
        levels=SimpleNamespace(
            **_constants(levels), chart=_with_bars(levels.chart), study_all=_study_all, describe=levels.describe
        ),
        exits=SimpleNamespace(
            **_constants(exits),
            **{
                name: getattr(exits, name)
                for name in (
                    "describe",
                    "fractions",
                    "parts",
                    "reached",
                    "stop_after",
                    "tighter",
                    "trail_distance",
                    "trail_stop",
                )
            },
            plan=_plan,
            simulate=_simulate,
        ),
        trade_odds=odds,
        watch=SimpleNamespace(patterns=_with_bars(watch.waiting_for), trend=_with_bars(watch.trend)),
        backtest=SimpleNamespace(
            **_constants(backtest),
            TF_STEP=models.TIMEFRAME_SECONDS,
            aggregate=_with_bars(backtest.aggregate),
            run_symbol=_with_bars(backtest.run_symbol),
            run_telegram=_run_telegram,
            one_at_a_time=_one_at_a_time,
            verdict=backtest.verdict,
            why=backtest.why,
        ),
        broker_time=broker_time,
        telegram_parser=SimpleNamespace(parse=telegram_parser.parse, targets=_targets, reached=exits.reached),
        telegram_profile=SimpleNamespace(
            **_constants(telegram_profile),
            build=_build,
            indicators=_profile_indicators,
            setups_from_book=_setups_from_book,
            setups_from_messages=_setups_from_messages,
        ),
    )
