"""Detalles de los repositorios que la comparación con el original no cubre: fallos de disco y archivos dañados."""

import csv
import json
import os
import shutil
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest

from app.domain.models import AGENT_NAMES, TradeOdds
from app.repositories import daily_excel, files
from app.repositories.daily_excel import DailyExcel
from app.repositories.history_csv import SIGNAL_HEADERS, SignalHistory, TelegramHistory
from app.repositories.odds import OddsRepository
from app.repositories.paths import DataPaths
from app.repositories.settings import AgentRepository, LotRepository
from app.repositories.signals import SIGNAL_CODEC, SignalRepository
from app.repositories.telegram_messages import load_messages
from app.repositories.telegram_trades import TRADE_CODEC, TelegramTradeRepository
from tests.characterization.storage_cases import daily_rows, signal, trade


def _blocked(*_: object, **__: object) -> None:
    raise PermissionError(13, "abierto en otro programa")


def _block_open(monkeypatch: pytest.MonkeyPatch, blocked: Path) -> None:
    """`blocked` no se puede abrir, como cuando lo tiene Excel."""
    original = Path.open

    def opening(path: Path, *arguments: Any, **options: Any) -> Any:
        if path == blocked:
            _blocked()
        return original(path, *arguments, **options)

    monkeypatch.setattr(Path, "open", opening)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def test_paths_are_the_original_ones(tmp_path: Path) -> None:
    paths = DataPaths(tmp_path, "XAUUSD")

    assert paths.signals("XAUUSD") == tmp_path / "senales.json"
    assert paths.signals("EURUSD") == tmp_path / "senales_EURUSD.json"


# ---------- Escritura atómica ----------


def test_failed_replace_keeps_previous_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "datos.json"
    files.write_json(path, {"a": 1})
    monkeypatch.setattr(os, "replace", _blocked)

    with pytest.raises(PermissionError):
        files.write_json(path, {"a": 2})

    assert json.loads(path.read_text(encoding="utf-8")) == {"a": 1}
    assert list(tmp_path.iterdir()) == [path]


def test_unsaved_records_stay_in_memory_and_are_saved_later(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stored, trades = [SIGNAL_CODEC.decode(signal(1))], [TRADE_CODEC.decode(trade(1))]
    signals = SignalRepository(tmp_path / "senales.json")
    telegram = TelegramTradeRepository(tmp_path / "telegram_senales.json")
    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", _blocked)
        assert signals.save(stored) == stored
        assert telegram.save(trades) == trades
    assert not signals.load()
    assert not telegram.load()

    signals.save(stored)
    telegram.save(trades)

    assert signals.load() == stored
    assert telegram.load() == trades


# ---------- Archivos dañados ----------


@pytest.mark.parametrize("content", [b'[{"id": ', b"", b'{"lots": {}}', b'["\xff"]'])
def test_damaged_file_is_copied_before_being_overwritten(
    tmp_path: Path, content: bytes, caplog: pytest.LogCaptureFixture
) -> None:
    path = tmp_path / "senales.json"
    path.write_bytes(content)
    repository = SignalRepository(path)

    assert repository.load() == []
    repository.save([SIGNAL_CODEC.decode(signal(1))])

    (copy,) = tmp_path.glob("senales.json.danado-*")
    assert copy.read_bytes() == content
    assert len(repository.load()) == 1
    assert copy.name in caplog.text


def test_each_damaged_file_gets_its_own_copy(tmp_path: Path) -> None:
    path = tmp_path / "senales.json"
    for content in (b"uno", b"dos", b"tres"):
        path.write_bytes(content)
        SignalRepository(path).load()

    assert {copy.read_bytes() for copy in tmp_path.glob("*.danado-*")} == {b"uno", b"dos", b"tres"}


def test_valid_records_survive_a_damaged_one(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    path = tmp_path / "senales.json"
    path.write_text(json.dumps([signal(1), signal(2, entry="secreto"), signal(3, nuevo=1)]), encoding="utf-8")

    loaded = SignalRepository(path).load()

    assert [s.id for s in loaded] == [signal(1)["id"], signal(3)["id"]]
    assert len(list(tmp_path.glob("*.danado-*"))) == 1
    assert "1: entry" in caplog.text
    assert "2: campos desconocidos nuevo" in caplog.text
    assert "secreto" not in caplog.text


def test_unreadable_or_uncopyable_file_is_never_taken_as_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "senales.json"
    path.write_bytes(b"roto")
    with monkeypatch.context() as patched:
        patched.setattr(shutil, "copy2", _blocked)
        with pytest.raises(PermissionError):
            SignalRepository(path).load()
    monkeypatch.setattr(Path, "read_bytes", _blocked)

    with pytest.raises(PermissionError):
        SignalRepository(path).load()


# ---------- Ajustes, probabilidades y mensajes ----------


def test_lots_default_to_none_and_failed_change_is_undone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "ajustes.json"
    path.write_text('{"lots": {"XAUUSD": 0.02, "EURUSD": "x"}, "otro": 1}', encoding="utf-8")
    lots = LotRepository(path, "XAUUSD")
    assert [lots.get(symbol) for symbol in ("XAUUSD", "EURUSD", "BTCUSD")] == [0.02, None, None]

    lots.set("BTCUSD", 0.5)
    monkeypatch.setattr(os, "replace", _blocked)
    with pytest.raises(PermissionError):
        lots.set("BTCUSD", 0.7)

    assert lots.get("BTCUSD") == LotRepository(path, "XAUUSD").get("BTCUSD") == 0.5
    assert json.loads(path.read_text(encoding="utf-8"))["otro"] == 1


def test_agents_start_off_except_patterns(tmp_path: Path) -> None:
    settings = AgentRepository(tmp_path / "agentes.json").load(("XAUUSD",))

    assert settings.enabled == {name: name == "patterns" for name in AGENT_NAMES}
    assert settings.close_at_all == {}


def test_close_at_all_ignores_unknown_symbols_and_targets(tmp_path: Path) -> None:
    path = tmp_path / "agentes.json"
    path.write_text('{"auto": true, "close_at_all": {"XAUUSD": 4, "EURUSD": 2, "OTRO": 1}}', encoding="utf-8")

    settings = AgentRepository(path).load(("XAUUSD", "EURUSD"))

    assert settings.enabled["auto"] is True
    assert settings.close_at_all == {"EURUSD": 2}


def test_odds_are_read_back_and_kept_in_memory_if_not_saved(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "probabilidades.json"
    OddsRepository(path).record(1, 0.5, "telegram")
    odds = OddsRepository(path)
    saved = odds.get(1)
    monkeypatch.setattr(os, "replace", _blocked)

    odds.record(2, 0.25, "distancias")

    assert isinstance(saved, TradeOdds)
    assert (saved.open, saved.basis, saved.time > 0) == (0.5, "telegram", True)
    assert odds.get(2) is not None
    assert OddsRepository(path).get(2) is None


def test_messages_are_optional(tmp_path: Path) -> None:
    path = tmp_path / "telegram_mensajes.json"
    message = {"canal": "CANAL", "id": 1, "fecha": "2025-06-15T10:00:00+00:00", "editado": None, "texto": "hola"}
    assert load_messages(path) == []
    path.write_text("roto", encoding="utf-8")
    assert load_messages(path) == []
    path.write_text(json.dumps([message]), encoding="utf-8")

    assert load_messages(path) == [message]


# ---------- CSV y Excel abiertos ----------


def test_locked_signal_history_is_retried_without_repeats(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    history = SignalHistory(tmp_path / "historial.csv")
    first, second = (SIGNAL_CODEC.decode(signal(n)) for n in (1, 2))
    assert history.append([first])
    with monkeypatch.context() as patched:
        _block_open(patched, history.path)
        assert not history.append([second])
        assert not history.append([second])
    assert history.version == 1

    assert history.append([second])

    assert history.version == 2
    assert [row["id"] for row in history.read_all()] == [first.id, second.id]


def test_unfinished_signal_has_no_row(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="aún no ha terminado"):
        SignalHistory(tmp_path / "historial.csv").append([SIGNAL_CODEC.decode(signal(1, outcome=None))])


def test_locked_telegram_history_keeps_rows_as_they_were(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "historial.csv"
    history = TelegramHistory(path)
    first, second = (TRADE_CODEC.decode(trade(n)) for n in (1, 2))
    with monkeypatch.context() as patched:
        _block_open(patched, path)
        assert not history.append(first)
        first.channel = "cambiado después"
        assert not history.append(second)
        assert not history.flush()

    assert history.flush()
    assert history.flush()

    assert [(row["id"], row["canal"]) for row in read_csv(path)] == [
        (first.id, "CANAL INVENTADO"),
        (second.id, "CANAL INVENTADO"),
    ]


def test_telegram_dates_are_local(tmp_path: Path) -> None:
    history = TelegramHistory(tmp_path / "historial.csv")
    history.append(replace(TRADE_CODEC.decode(trade(1)), posted=datetime(2025, 3, 4, 5, 6, 7).timestamp()))

    (row,) = read_csv(tmp_path / "historial.csv")

    assert row["fecha_mensaje"] == "2025-03-04 05:06:07"


def test_locked_workbook_is_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    history = SignalHistory(tmp_path / "historial.csv")
    history.append(map(SIGNAL_CODEC.decode, daily_rows()))
    paths = tmp_path / "todas.xlsx", tmp_path / "operadas.xlsx"
    excel = DailyExcel(*paths, "USD")
    with monkeypatch.context() as patched:
        patched.setattr(os, "replace", _blocked)
        failed = excel.update(history, date(2025, 6, 16))

    saved = excel.update(history, date(2025, 6, 16))

    assert not failed.saved
    assert failed.message == "No se pudo guardar todas.xlsx y operadas.xlsx: ciérralo en Excel y se guardará solo."
    assert saved.saved
    assert saved.operated == failed.operated
    assert {path.name for path in tmp_path.iterdir()} == {"historial.csv", "todas.xlsx", "operadas.xlsx"}


def test_workbooks_are_written_only_when_they_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    history = SignalHistory(tmp_path / "historial.csv")
    history.append(map(SIGNAL_CODEC.decode, daily_rows()))
    paths = tmp_path / "todas.xlsx", tmp_path / "operadas.xlsx"
    excel = DailyExcel(*paths, "USD")
    excel.update(history, date(2025, 6, 16))
    monkeypatch.setattr(daily_excel, "_write_workbook", _blocked)
    assert excel.update(history, date(2025, 6, 17)).saved

    paths[0].unlink()

    assert not excel.update(history, date(2025, 6, 17)).saved


def test_unreadable_history_keeps_last_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    history = SignalHistory(tmp_path / "historial.csv")
    history.append(map(SIGNAL_CODEC.decode, daily_rows()))
    excel = DailyExcel(tmp_path / "todas.xlsx", tmp_path / "operadas.xlsx", "USD")
    before = excel.update(history, date(2025, 6, 16))
    _block_open(monkeypatch, history.path)

    after = excel.update(history, date(2025, 6, 16))

    assert not after.saved
    assert after.message.startswith("No se pudo leer historial.csv")
    assert after.operated == before.operated


def test_damaged_workbook_does_not_stop_the_other(tmp_path: Path) -> None:
    (tmp_path / "todas.xlsx").write_bytes(b"no es un libro")
    excel = DailyExcel(tmp_path / "todas.xlsx", tmp_path / "operadas.xlsx", "USD")

    summary = excel.update(SignalHistory(tmp_path / "historial.csv"), date(2025, 6, 16))

    assert not summary.saved
    assert (tmp_path / "operadas.xlsx").exists()
    assert (tmp_path / "todas.xlsx").read_bytes() == b"no es un libro"


def test_incomplete_rows_do_not_count() -> None:
    complete = dict.fromkeys(SIGNAL_HEADERS, "") | {
        "fecha_resultado": "2025-06-15 10:00",
        "resultado_usd": "1.5",
        "resultado": "ganadora",
    }
    rows = [complete, complete | {"resultado_usd": ""}, complete | {"fecha_resultado": "ayer"}, {}]

    days = daily_excel.aggregate(rows, operated_only=False)

    assert [(day, totals.trades, totals.profit) for day, totals in days.items()] == [(date(2025, 6, 15), 1, 1.5)]
