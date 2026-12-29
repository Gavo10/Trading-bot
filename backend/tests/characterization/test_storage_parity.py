"""Los repositorios leen y escriben los mismos archivos que el original (ver `generate_storage_reference`)."""

import json
import time
from collections.abc import Iterable
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.domain.daily import operated_days
from app.domain.models import AgentSettings
from app.repositories import signals, telegram_trades
from app.repositories.odds import OddsRepository
from app.repositories.settings import AgentRepository, LotRepository
from app.repositories.signals import SIGNAL_CODEC, SignalRepository
from app.repositories.telegram_trades import TRADE_CODEC, TelegramTradeRepository
from legacy_formats import OBSOLETE_SIGNAL_FIELDS, upgrade_signal
from tests.characterization import storage_cases as cases
from tests.characterization.cases import NEW_SETUPS

REFERENCES = cases.REFERENCES_DIR
NEW_FIELDS = {
    "opening",
    "partial",
    "stop_pending",
    "final_tp",
    "close_at_auto",
}  # órdenes a medias y TP movido: el original no los guardaba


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

    optional = (
        *("text", "fixes", "prob_edge", "prob_open", "prob_target", "prob_live"),
        *("close_at", "close_at_auto", "closing", "hidden"),
    )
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

    enabled = cases.AGENTS | dict.fromkeys(NEW_SETUPS, False)  # los agentes nuevos: apagados
    assert agents == AgentSettings(enabled=enabled, close_at_all=cases.CLOSE_AT_ALL)  # type: ignore[arg-type]
    assert text_of(tmp_path / "ajustes.json") == text_of(REFERENCES / "ajustes.json")
    saved = json.loads(text_of(tmp_path / "agentes.json"))
    for name in NEW_SETUPS:
        assert saved.pop(name) is False
    assert saved == json.loads(text_of(REFERENCES / "agentes.json"))


def test_odds_file_is_the_same(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    expected = text_of(REFERENCES / "probabilidades.json")
    monkeypatch.setattr(time, "time", lambda: json.loads(expected)["501"]["time"] + 0.9)
    odds = OddsRepository(tmp_path / "registros" / "probabilidades.json")

    for ticket, probability, basis in cases.ODDS:
        odds.record(ticket, probability, basis)  # type: ignore[arg-type]

    assert text_of(tmp_path / "registros" / "probabilidades.json") == expected


def test_operated_days_are_the_same() -> None:
    signals = map(SIGNAL_CODEC.decode, cases.daily_rows())

    days = operated_days(signals, date.fromtimestamp(cases.BASE_TIME + 86400))

    expected = json.loads(text_of(REFERENCES / "operadas.json"))
    assert [{"date": day.isoformat(), **asdict(totals)} for day, totals in days] == expected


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
