"""Integridad y cobertura de las referencias guardadas. No necesita el proyecto original."""

from typing import Any

import pytest

from tests.characterization import reference
from tests.characterization.candles import H1, H4, M15, M30, MARKETS, history, resample
from tests.characterization.cases import CASES, input_fingerprints
from tests.characterization.coverage import SETUPS, count_signals, missing_signals, table_rows
from tests.characterization.telegram_messages import MESSAGES

MAX_TOTAL_BYTES = 2 * 1024 * 1024
SIDES = ("long", "short")


@pytest.fixture(scope="module")
def references() -> dict[str, Any]:
    return {name: reference.load(name) for name in CASES}


@pytest.fixture(scope="module")
def manifest() -> Any:
    return reference.load("manifest")


def test_there_is_one_file_per_case() -> None:
    files = {path.stem for path in reference.REFERENCES_DIR.glob("*.json")}

    assert files == {*CASES, "manifest"}


def test_total_size_is_reasonable() -> None:
    assert sum(path.stat().st_size for path in reference.REFERENCES_DIR.glob("*.json")) < MAX_TOTAL_BYTES


def test_synthetic_candles_have_not_changed(manifest: Any) -> None:
    assert input_fingerprints() == manifest["inputs"]


def test_resampled_candles_match_original_aggregate(references: dict[str, Any]) -> None:
    for market in MARKETS:
        for tf, step in (("M15", M15), ("M30", M30), ("H1", H1), ("H4", H4)):
            expected = references["backtest"]["aggregate"][market.name][tf]["sha256"]
            assert reference.fingerprint(resample(history(market), step)) == expected


def test_every_strategy_and_side_has_signals(references: dict[str, Any], manifest: Any) -> None:
    assert missing_signals(references) == []
    assert count_signals(references) == manifest["signals"]


def test_some_signals_are_rejected_by_spread(references: dict[str, Any]) -> None:
    for market in MARKETS:
        case = references["signals"][f"{market.name} M15"]
        assert 0 < len(case["scan"]["rows"]) < case["scan_count_without_spread"]


def test_zones_cover_kinds_sides_and_invalidation(references: dict[str, Any]) -> None:
    zones = [zone for market in MARKETS for zone in table_rows(references["zones"][market.name]["find_zones"])]
    seen = {(zone["tf"], zone["kind"], zone["side"], zone["end"] is None) for zone in zones}

    assert seen == {
        (tf, kind, side, open_)
        for tf in ("H1", "H4")
        for kind in ("ob", "fvg")
        for side in SIDES
        for open_ in (True, False)
    }


def test_levels_cover_impulses_and_study(references: dict[str, Any]) -> None:
    charts = references["levels"]["chart"].values()
    assert {chart["fib"]["dir"] for chart in charts if chart["fib"]} == {1, -1}
    assert {level["role"] for chart in charts for level in chart["sr"]} == {"support", "resistance"}

    for study in references["levels"]["study_all"].values():
        assert set(study) == {"timeframes"}
        assert set(study["timeframes"]) == {"M15", "M30", "H1"}
        assert all(row["trades"] > 0 for result in study["timeframes"].values() for row in result["rows"])


def test_exits_cover_every_outcome(references: dict[str, Any]) -> None:
    results = references["exits"]["simulate"].values()

    assert {result and result[3] for result in results} == {"sl", "tp", "horizon", None}


def test_watch_covers_waiting_confirming_and_blocked(references: dict[str, Any]) -> None:
    items = [item for case in references["watch"].values() for item in case["patterns"]]
    confirming = {(item["setup"], item["side"]) for item in items if item["short"].startswith("confirmación")}

    assert confirming == {(setup, side) for setup in ("pullback", "rsi", "breakout") for side in SIDES}
    assert any(item["short"] == "spread alto" for item in items)
    assert {case["trend"]["dir"] for case in references["watch"].values() if case["trend"]} == {-1, 0, 1}


def test_backtest_covers_strategies_and_verdicts(references: dict[str, Any]) -> None:
    results = [result for market in references["backtest"]["run_symbol"].values() for result in market]
    with_trades = {result["setup"] for result in results if result["trades"]}

    assert with_trades == set(SETUPS)
    assert {result["verdict"] for result in results} == {"rentable", "sin confirmar", "no rentable"}
    assert len(references["backtest"]["run_telegram"]) == 3
    assert all(channel["trades"] >= 30 for channel in references["backtest"]["run_telegram"])


def test_telegram_parser_covers_every_kind(references: dict[str, Any]) -> None:
    parsed = references["telegram_parser"]["parse"]

    assert {name: text for name, (text, _) in parsed.items()} == MESSAGES
    assert {result["kind"] for _, result in parsed.values() if result} == {
        "setup",
        "announcement",
        "invalid",
        "tp_hit",
        "other_symbol",
    }
    assert any(result is None for _, result in parsed.values())


def test_outcomes_cover_every_result(references: dict[str, Any]) -> None:
    case = references["signals_outcome"]
    paths = {tuple(result) for result in case["paths"].values()}
    after_signals = {row[key][0] for row in table_rows(case["history"]) for key in ("tp1", "tp")}

    assert {result for result, _ in paths} == {"won", "lost", None}
    assert after_signals == {"won", "lost", None}


def test_profile_covers_matches_style_and_missing_data(references: dict[str, Any]) -> None:
    built = references["telegram_profile"]["build"]
    style = [trait for profile in built.values() for trait in profile["style"]]

    assert {trait["more"] for trait in style} == {True, False}
    assert all(0 < built["todas"][key] < 1 for key in ("tp1_rate", "random_tp1_rate"))
    assert 10 <= built["todas"]["tp1_known"] < built["todas"]["matched"] < built["todas"]["signals"]
    assert built["pocas señales"]["matched"] > 0
    assert built["pocas señales"]["traits"] == []
