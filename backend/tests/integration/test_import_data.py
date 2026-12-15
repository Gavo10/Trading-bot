"""Importación de una carpeta como la del original, con datos inventados."""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

import import_data
from app.core.config import Settings
from app.domain.models import AGENT_NAMES
from app.repositories.history_csv import SIGNAL_HEADERS, SignalHistory
from app.repositories.odds import OddsRepository
from app.repositories.paths import DataPaths
from app.repositories.settings import AgentRepository, LotRepository
from app.repositories.signals import SignalRepository
from app.repositories.telegram_messages import load_messages
from app.repositories.telegram_trades import TelegramTradeRepository
from tests.characterization.storage_cases import (
    LEGACY_SIGNAL_CSV,
    LEGACY_TELEGRAM_CSV,
    REFERENCES_DIR,
    SYMBOLS,
    dump_workbook,
    legacy_signals,
    signal,
    trade,
)

MESSAGES = [
    {"canal": "CANAL Ñ", "id": 1, "fecha": "2025-06-15T10:00:00+00:00", "editado": None, "texto": "Gold Sell Zone"},
]
SECRET = "no-se-copia"


@pytest.fixture(autouse=True)
def _settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Sin el .env ni las variables de quien ejecuta las pruebas, y sin esperas."""
    settings = Settings.model_construct(symbol="XAUUSD", extra_symbols=("EURUSD", "BTCUSD"), data_dir=tmp_path / "data")
    monkeypatch.setattr(import_data, "get_settings", lambda: settings)
    monkeypatch.setattr(import_data, "SETTLE_SECONDS", 0)


def write(path: Path, content: object) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(content), encoding="utf-8")


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """Datos de varias versiones, con operaciones abiertas y agentes encendidos."""
    root = tmp_path / "original"
    root.mkdir()
    old = signal(20, timeframe="M5", outcome=None, logged=False)
    write(
        root / "senales.json",
        [
            *legacy_signals(),
            {**old, "id": "M5-abandonada"},
            {**old, "id": "M5-abierta", "ticket": 77, "status": "accepted"},
            {**old, "id": "M5-terminada", "outcome": "won", "logged": True},
        ],
    )
    write(root / "senales_EURUSD.json", [signal(1, symbol="EURUSD", id="EURUSD-1")])
    write(
        root / "telegram_senales.json", [trade(1), trade(2, status="open", outcome=None), trade(3, status="executing")]
    )
    write(root / "ajustes.json", {"lot": 0.02})
    write(root / "agentes.json", {"patterns": True, "telegram": True, "zones": False, "auto": True, "tp1_all": True})
    write(root / "registros" / "probabilidades.json", {"77": {"open": 0.5, "basis": "telegram", "time": 1}})
    write(root / "registros" / "telegram_mensajes.json", MESSAGES)
    (root / "registros" / "historial_senales.csv").write_bytes(LEGACY_SIGNAL_CSV.encode("utf-8-sig"))
    (root / "registros" / "historial_telegram.csv").write_bytes(LEGACY_TELEGRAM_CSV.encode("utf-8-sig"))
    (root / ".env").write_text(SECRET, encoding="utf-8")
    (root / "telegram.session").write_text(SECRET, encoding="utf-8")
    return root


def fingerprint(root: Path) -> dict[str, tuple[str, int]]:
    """Contenido y fecha de cada archivo."""
    return {
        str(path.relative_to(root)): (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
        for path in root.rglob("*")
        if path.is_file()
    }


def run(source: Path, *options: str) -> int:
    return import_data.main(["--from", str(source), *options])


def test_everything_is_imported_and_source_is_untouched(
    source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = fingerprint(source)

    assert run(source) == 0

    paths = DataPaths(tmp_path / "data", "XAUUSD")
    imported = {s.id: s for s in SignalRepository(paths.signals("XAUUSD")).load()}
    assert fingerprint(source) == before
    assert len(imported) == len(legacy_signals()) + 2
    assert {"M5-abierta", "M5-terminada"} < imported.keys()
    assert [s.symbol for s in SignalRepository(paths.signals("EURUSD")).load()] == ["EURUSD"]
    assert [t.status for t in TelegramTradeRepository(paths.telegram_trades).load()] == ["closed", "open", "executing"]
    assert LotRepository(paths.lots, "XAUUSD").get("XAUUSD") == 0.02
    assert OddsRepository(paths.odds).get(77) is not None
    assert load_messages(paths.telegram_messages) == MESSAGES
    (row,) = SignalHistory(paths.signal_history).read_all()
    assert (list(row), row["patron"], row["simbolo"]) == (list(SIGNAL_HEADERS), "Reversión RSI, vieja", "")
    assert "2025-06-15 00:00:00" in str(dump_workbook(paths.daily_all))
    assert "2025-06-15 00:00:00" not in str(dump_workbook(paths.daily_operated))
    output = capsys.readouterr().out
    assert "senales.json: 1 señales abiertas de M5" in output
    assert "ATENCIÓN: senales.json: 1 operaciones ABIERTAS" in output
    assert "ATENCIÓN: telegram_senales.json: 1 operaciones ABIERTAS" in output
    assert "ATENCIÓN: telegram_senales.json: 1 órdenes enviándose" in output
    assert ".env y telegram.session no se copian" in output


def test_signals_of_retired_strategies_are_kept(source: Path, tmp_path: Path) -> None:
    retired = ["scalp", "nyopen", "eumorning"]
    write(
        source / "senales_BTCUSD.json",
        [signal(n, symbol="BTCUSD", setup=name, exit_at=1750000000) for n, name in enumerate(retired)],
    )

    assert run(source) == 0

    imported = SignalRepository(tmp_path / "data" / "senales_BTCUSD.json").load()
    assert {s.setup for s in imported} == set(retired)


def test_agents_are_imported_off(source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(source)

    settings = AgentRepository(tmp_path / "data" / "agentes.json").load(SYMBOLS)
    assert settings.enabled == {name: name == "patterns" for name in AGENT_NAMES}
    assert settings.close_at_all == dict.fromkeys(SYMBOLS, 1)
    assert "estaban encendidos y se importan apagados: telegram, auto" in capsys.readouterr().out


def test_secrets_are_not_copied_and_nothing_temporary_is_left(source: Path, tmp_path: Path) -> None:
    run(source)

    files = [path for path in (tmp_path / "data").rglob("*") if path.is_file()]
    assert not any(SECRET.encode() in path.read_bytes() for path in files)
    assert {path.name for path in (tmp_path / "data").iterdir()} == {
        "senales.json",
        "senales_EURUSD.json",
        "telegram_senales.json",
        "ajustes.json",
        "agentes.json",
        "registros",
    }
    assert {path.suffix for path in files} == {".json", ".csv", ".xlsx"}


def test_output_has_no_account_data(source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(source)

    output = "".join(capsys.readouterr()).replace(str(tmp_path), "")  # la carpeta lleva el número de la ejecución
    assert not [text for text in ("77", "2650", "CANAL", "0.02", "7001") if text in output]


def test_files_written_by_the_original_are_imported_complete(tmp_path: Path) -> None:
    root = tmp_path / "original"
    (root / "registros").mkdir(parents=True)
    for name in ("senales.json", "telegram_senales.json", "ajustes.json", "agentes.json"):
        (root / name).write_bytes((REFERENCES_DIR / name).read_bytes())
    for name in ("probabilidades.json", "historial_senales.csv", "historial_telegram.csv"):
        (root / "registros" / name).write_bytes((REFERENCES_DIR / name).read_bytes())

    assert run(root) == 0

    for name in ("historial_senales.csv", "historial_telegram.csv", "probabilidades.json"):
        assert (tmp_path / "data" / "registros" / name).read_bytes() == (REFERENCES_DIR / name).read_bytes()
    assert (
        SignalRepository(tmp_path / "data" / "senales.json").load()
        == SignalRepository(REFERENCES_DIR / "senales.json").load()
    )


def test_dry_run_writes_nothing(source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = fingerprint(tmp_path)

    assert run(source, "--dry-run") == 0

    assert fingerprint(tmp_path) == before
    assert not (tmp_path / "data").exists()
    assert "no se ha escrito nada" in capsys.readouterr().out


def test_second_run_needs_replace_and_keeps_a_copy(source: Path, tmp_path: Path) -> None:
    run(source)
    (tmp_path / "data" / "senales_VIEJO.json").write_text("[]", encoding="utf-8")
    first = fingerprint(tmp_path / "data")

    assert run(source) == 1
    assert fingerprint(tmp_path / "data") == first
    assert run(source, "--replace") == 0

    (backup,) = (tmp_path / "data").glob("respaldo-*")
    assert fingerprint(backup) == first
    assert not (tmp_path / "data" / "senales_VIEJO.json").exists()
    assert (tmp_path / "data" / "senales.json").read_bytes() == (backup / "senales.json").read_bytes()


def test_failed_replace_restores_previous_data(source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    run(source)
    before = fingerprint(tmp_path / "data")
    original = os.replace

    def replace(origin: Path, destination: Path) -> None:
        if Path(destination) == tmp_path / "data" / "registros" / "historial_telegram.csv" and replace.fail:  # type: ignore[attr-defined]
            replace.fail = False  # type: ignore[attr-defined]
            raise PermissionError(13, "abierto en Excel")
        original(origin, destination)

    replace.fail = True  # type: ignore[attr-defined]
    monkeypatch.setattr(os, "replace", replace)

    assert run(source, "--replace") == 1

    assert fingerprint(tmp_path / "data") == before


@pytest.mark.parametrize("folder", [".", "data", "registros/copia"])
def test_target_inside_source_is_rejected(source: Path, folder: str) -> None:
    before = fingerprint(source)

    assert run(source, "--to", str(source / folder)) == 1
    assert run(source, "--to", str(source / folder), "--replace", "--dry-run") == 1

    assert fingerprint(source) == before


@pytest.mark.parametrize(
    ("name", "content", "reason"),
    [
        ("senales.json", b'[{"id": ', "senales.json no se puede importar"),
        ("senales.json", b"[9876]", "registro 0: no es un objeto"),
        (
            "senales.json",
            json.dumps([signal(1, entry="9876")]).encode(),
            "registro 0: no se conservarían los campos entry",
        ),
        (
            "senales.json",
            json.dumps([signal(1, nuevo=9876)]).encode(),
            "registro 0: no se conservarían los campos nuevo",
        ),
        ("senales.json", json.dumps([signal(1, status="9876")]).encode(), "registro 0: status"),
        ("senales.json", json.dumps([signal(1, symbol="EURUSD")]).encode(), "revisa SYMBOL"),
        ("registros/telegram_mensajes.json", b'[{"canal": 9876}]', "telegram_mensajes.json no se puede importar"),
        ("registros/probabilidades.json", b'{"x": {}}', "tickets que no son un n"),
    ],
)
def test_damaged_source_imports_nothing(
    source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], name: str, content: bytes, reason: str
) -> None:
    (source / name).write_bytes(content)

    assert run(source) == 1

    error = capsys.readouterr().err
    assert reason in error
    assert "9876" not in error
    assert not (tmp_path / "data").exists()


def test_empty_source_is_rejected(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "vacia").mkdir()

    assert run(tmp_path / "vacia") == 1
    assert run(tmp_path / "no-existe") == 1

    assert "No hay datos" in capsys.readouterr().err


def test_csv_with_other_columns_is_set_aside(source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (source / "registros" / "historial_senales.csv").write_text("id;fecha\r\n1;ayer\r\n", encoding="utf-8", newline="")

    assert run(source) == 0

    records = tmp_path / "data" / "registros"
    assert (records / "historial_senales_formato_anterior.csv").read_text(encoding="utf-8-sig") == "id;fecha\n1;ayer\n"
    assert not (records / "historial_senales.csv").exists()
    assert "tiene otras columnas" in capsys.readouterr().out


def test_verification_failure_leaves_target_empty(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(LotRepository, "get", lambda *_: 0.09)

    assert run(source) == 1

    assert "no coinciden: ajustes.json" in capsys.readouterr().err
    assert list((tmp_path / "data").iterdir()) == []


# ---------- Original en marcha ----------


class Writer:
    """Cambia o bloquea los archivos del original en las primeras lecturas."""

    def __init__(self, path: Path, steps: list[bytes | None]) -> None:
        self.path, self.steps, self.read = path, steps, Path.read_bytes

    def __call__(self, path: Path) -> bytes:
        if path == self.path and self.steps:
            content = self.steps.pop(0)
            if content is None:
                raise PermissionError(13, "se está reemplazando")
            return content
        return self.read(path)


def patch_reads(monkeypatch: pytest.MonkeyPatch, writer: Writer) -> None:
    monkeypatch.setattr(Path, "read_bytes", lambda path: writer(path))


def test_half_written_and_locked_files_are_read_again(
    source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_reads(monkeypatch, Writer(source / "ajustes.json", [b'{"lo', None, b'{"lot": 0.5}']))

    assert run(source) == 0

    assert LotRepository(tmp_path / "data" / "ajustes.json", "XAUUSD").get("XAUUSD") == 0.02


def test_source_that_never_settles_is_rejected(source: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    changes: list[Any] = [str(n).encode() for n in range(import_data.READ_ATTEMPTS)]
    patch_reads(monkeypatch, Writer(source / "ajustes.json", changes))

    assert run(source) == 1

    assert not (tmp_path / "data").exists()
