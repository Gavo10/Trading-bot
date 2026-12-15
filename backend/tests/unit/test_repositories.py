"""Detalles de los repositorios que la comparación con el original no cubre: fallos de disco y archivos dañados."""

import json
import os
import shutil
from pathlib import Path

import pytest

from app.domain.models import AGENT_NAMES, TradeOdds
from app.repositories import files
from app.repositories.odds import OddsRepository
from app.repositories.paths import DataPaths
from app.repositories.settings import AgentRepository, LotRepository
from app.repositories.signals import MAX_STORED, SIGNAL_CODEC, SignalRepository
from app.repositories.telegram_messages import load_messages
from app.repositories.telegram_trades import TRADE_CODEC, TelegramTradeRepository
from tests.characterization.storage_cases import signal, trade


def _blocked(*_: object, **__: object) -> None:
    raise PermissionError(13, "abierto en otro programa")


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


# ---------- Recorte ----------


def test_operated_signals_stay_while_they_are_charted(tmp_path: Path) -> None:
    day, operated = 86400, {"ticket": 7, "status": "archived"}
    newer = [signal(1000 + n) for n in range(MAX_STORED)]
    latest = max(item["outcome_time"] for item in newer)
    older = [
        signal(1, id="reciente", outcome_time=latest - 6 * day, **operated),
        signal(2, id="antigua", outcome_time=latest - 9 * day, **operated),
        signal(3, id="no operada", outcome_time=latest - day),
    ]

    kept = SignalRepository(tmp_path / "senales.json").save(map(SIGNAL_CODEC.decode, [*older, *newer]))

    assert {s.id for s in kept} == {item["id"] for item in newer} | {"reciente"}
