"""Los repositorios leen y escriben los mismos archivos que el original (ver `generate_storage_reference`)."""

import csv
import io
import json
import time
from collections.abc import Iterable
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from openpyxl import Workbook

from app.domain.models import AgentSettings
from app.repositories import signals, telegram_trades
from app.repositories.daily_excel import SHEET, DailyExcel
from app.repositories.history_csv import SIGNAL_HEADERS, TELEGRAM_HEADERS, SignalHistory, TelegramHistory, encode_rows
from app.repositories.odds import OddsRepository
from app.repositories.settings import AgentRepository, LotRepository
from app.repositories.signals import SIGNAL_CODEC, SignalRepository
from app.repositories.telegram_trades import TRADE_CODEC, TelegramTradeRepository
from legacy_formats import OBSOLETE_SIGNAL_FIELDS, read_csv, upgrade_signal
from tests.characterization import storage_cases as cases

REFERENCES = cases.REFERENCES_DIR
NEW_FIELDS = {"opening", "partial", "stop_pending"}  # órdenes a medias: el original no las guardaba


def text_of(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def without_empty_options(name: str, optional: Iterable[str], *, ensure_ascii: bool) -> str:
    """El archivo del original sin las claves opcionales vacías, que el original lee igual que si no estuvieran. De paso
    comprueba que el resto del formato es el de `json.dumps` con esas opciones."""
    text = text_of(REFERENCES / name)
    items = json.loads(text)
    assert json.dumps(items, indent=1, ensure_ascii=ensure_ascii) == text
    kept = [
        {key: value for key, value in item.items() if key not in optional or (value is not None and value is not False)}
        for item in items
    ]
    return json.dumps(kept, indent=1, ensure_ascii=ensure_ascii)


def test_signals_file_is_the_same(tmp_path: Path) -> None:
    path = tmp_path / "senales.json"

    SignalRepository(path).save(SignalRepository(REFERENCES / "senales.json").load())

    optional = ("planned", "parts", "prob_edge", "prob_open", "prob_target", "prob_live", "close_at_auto", "closing")
    assert text_of(path) == without_empty_options("senales.json", optional, ensure_ascii=True)


def test_telegram_file_is_the_same(tmp_path: Path) -> None:
    path = tmp_path / "telegram_senales.json"

    TelegramTradeRepository(path).save(TelegramTradeRepository(REFERENCES / "telegram_senales.json").load())

    optional = ("text", "fixes", "prob_edge", "prob_open", "prob_target", "prob_live", "close_at", "closing", "hidden")
    assert text_of(path) == without_empty_options("telegram_senales.json", optional, ensure_ascii=False)


def test_references_cover_every_field_and_status() -> None:
    stored = SignalRepository(REFERENCES / "senales.json").load()
    trades = TelegramTradeRepository(REFERENCES / "telegram_senales.json").load()

    for records in (stored, trades):
        filled = {name for record in records for name, value in asdict(record).items() if value not in (None, False)}
        assert set(asdict(records[0])) - filled - NEW_FIELDS == set()
    assert {s.status for s in stored} == {
        "pending",
        "missed",
        "accepted",
        "rejected",
        "declined",
        "archived",
        "dropped",
    }
    assert {s.outcome for s in stored} == {None, "won", "lost", "no_result", "closed"}
    assert {t.status for t in trades} == {"waiting", "executing", "open", "closed", "skipped", "expired"}
    assert {t.outcome for t in trades} == {None, "won", "lost", "closed"}


def logged_ids(name: str) -> list[str]:
    with (REFERENCES / name).open(encoding="utf-8-sig", newline="") as file:
        return [row["id"].removeprefix("﻿") for row in csv.DictReader(file)]


def test_signal_history_is_the_same(tmp_path: Path) -> None:
    stored = {s.id: s for s in SignalRepository(REFERENCES / "senales.json").load()}
    history = SignalHistory(tmp_path / "registros" / "historial_senales.csv")

    for signal_id in logged_ids("historial_senales.csv"):
        assert history.append([stored[signal_id]])

    assert history.path.read_bytes() == (REFERENCES / "historial_senales.csv").read_bytes()


def test_telegram_history_is_the_same(tmp_path: Path) -> None:
    stored = {t.id: t for t in TelegramTradeRepository(REFERENCES / "telegram_senales.json").load()}
    path = tmp_path / "registros" / "historial_telegram.csv"
    history = TelegramHistory(path)

    for trade_id in logged_ids("historial_telegram.csv"):
        assert history.append(stored[trade_id])

    assert cases.neutral_times(path.read_bytes()) == (REFERENCES / "historial_telegram.csv").read_bytes()


def test_same_finished_records_are_trimmed() -> None:
    expected = json.loads(text_of(REFERENCES / "recortadas.json"))

    kept_signals = signals.prune(map(SIGNAL_CODEC.decode, cases.many_signals()))
    kept_trades = telegram_trades.prune(map(TRADE_CODEC.decode, cases.many_trades()))

    assert [s.id for s in kept_signals] == expected["senales"]
    assert [t.id for t in kept_trades] == expected["telegram"]


def test_settings_files_are_the_same(tmp_path: Path) -> None:
    lots = LotRepository(tmp_path / "ajustes.json", "XAUUSD")
    for symbol, lot in cases.LOTS:
        lots.set(symbol, lot)
    agents = AgentRepository(REFERENCES / "agentes.json").load(cases.SYMBOLS)
    AgentRepository(tmp_path / "agentes.json").save(agents)

    assert agents == AgentSettings(enabled=cases.AGENTS, close_at_all=cases.CLOSE_AT_ALL)  # type: ignore[arg-type]
    for name in ("ajustes.json", "agentes.json"):
        assert text_of(tmp_path / name) == text_of(REFERENCES / name)


def test_odds_file_is_the_same(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    expected = text_of(REFERENCES / "probabilidades.json")
    monkeypatch.setattr(time, "time", lambda: json.loads(expected)["501"]["time"] + 0.9)
    odds = OddsRepository(tmp_path / "registros" / "probabilidades.json")

    for ticket, probability, basis in cases.ODDS:
        odds.record(ticket, probability, basis)  # type: ignore[arg-type]

    assert text_of(tmp_path / "registros" / "probabilidades.json") == expected


def test_workbooks_are_the_same(tmp_path: Path) -> None:
    expected = json.loads(text_of(REFERENCES / "excel.json"))
    history = SignalHistory(tmp_path / "historial.csv")
    history.append(map(SIGNAL_CODEC.decode, cases.daily_rows()))
    paths = tmp_path / "todas.xlsx", tmp_path / "operadas.xlsx"
    existing = Workbook()
    existing.worksheets[0].title = cases.OTHER_SHEET
    existing.worksheets[0]["A1"] = "se conserva"
    existing.create_sheet(SHEET)["A40"] = "se borra"
    existing.save(paths[1])

    summary = DailyExcel(*paths, "USD").update(history, date.fromtimestamp(cases.BASE_TIME + 86400))

    assert {path.stem: cases.dump_workbook(path) for path in paths} == {k: expected[k] for k in ("todas", "operadas")}
    assert [{"date": day.isoformat(), **asdict(totals)} for day, totals in summary.operated] == expected["operated"]
    assert summary.currency == expected["currency"]


# ---------- Formatos anteriores ----------


def test_legacy_signals_are_upgraded_like_the_original() -> None:
    expected: list[dict[str, Any]] = json.loads(text_of(REFERENCES / "anteriores" / "senales.json"))

    upgraded = {
        item["id"]: SIGNAL_CODEC.encode(SIGNAL_CODEC.decode(upgrade_signal(item, "XAUUSD")))
        for item in cases.legacy_signals()
    }

    assert len(upgraded) == len(expected)
    for original in expected:
        # `agent_tried` era sí o no: el original lo deja así y aquí pasa a la lista de agentes.
        compared = {name for name in original if name not in (*OBSOLETE_SIGNAL_FIELDS, "agent_tried")}
        assert {name: upgraded[original["id"]][name] for name in compared} == {n: original[n] for n in compared}


@pytest.mark.parametrize(
    ("name", "legacy", "headers"),
    [
        ("historial_senales.csv", cases.LEGACY_SIGNAL_CSV, SIGNAL_HEADERS),
        ("historial_telegram.csv", cases.LEGACY_TELEGRAM_CSV, TELEGRAM_HEADERS),
    ],
)
def test_legacy_csv_gets_new_columns_like_the_original(name: str, legacy: str, headers: tuple[str, ...]) -> None:
    rows, is_current = read_csv(legacy.encode("utf-8-sig"), headers)

    assert is_current
    assert encode_rows([headers, *rows], bom=True) == (REFERENCES / "anteriores" / name).read_bytes()


def test_references_keep_bom_and_windows_line_endings() -> None:
    """Git no debe convertirlos (ver .gitattributes)."""
    for name in ("historial_senales.csv", "historial_telegram.csv"):
        content = (REFERENCES / name).read_bytes()
        assert content.startswith(b"\xef\xbb\xbf")
        assert content.count(b"\r\n") == content.count(b"\n") == len(list(csv.reader(io.StringIO(content.decode()))))
