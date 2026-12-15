"""Copia los datos del bot original a la carpeta de datos del nuevo.

Uso, desde la raíz: backend\\.venv\\Scripts\\python.exe scripts\\import_data.py --from <original> [--to <carpeta>]
[--dry-run] [--replace]

Del original solo lee, y puede estar en marcha. Prepara todo en una carpeta temporal dentro del destino, lo comprueba
releyéndolo y solo entonces lo pone en su sitio. Escribe recuentos, nunca datos de la cuenta.
"""

import argparse
import os
import shutil
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.core.config import get_settings
from app.domain.models import AgentSettings, Signal, TelegramTrade, TradeOdds
from app.repositories import signals, telegram_trades
from app.repositories.daily_excel import DailyExcel
from app.repositories.files import parse_json, replacing, write_json
from app.repositories.history_csv import SIGNAL_HEADERS, TELEGRAM_HEADERS, SignalHistory, encode_rows
from app.repositories.odds import ODDS_CODEC, OddsRepository
from app.repositories.paths import DataPaths
from app.repositories.records import describe
from app.repositories.settings import AgentRepository, LotRepository
from app.repositories.telegram_messages import load_messages, parse_messages
from legacy_formats import decode_exactly, is_abandoned, read_agents, read_csv, read_lots, upgrade_signal

READ_ATTEMPTS = 10
SETTLE_SECONDS = 0.5
CURRENCY = "USD"  # la de los tres símbolos
OLD_FORMAT_SUFFIX = "_formato_anterior"


class DataImportError(Exception):
    """No se ha importado nada. El mensaje es para quien lo ejecuta."""


@dataclass(slots=True)
class Item:
    """Un archivo por importar. `read` lee del destino lo que tiene que ser igual a `expected`."""

    name: str
    target: Path
    found: int
    expected: Any
    write: Callable[[Path], None]
    read: Callable[[Path], Any]
    count: int
    excluded: int = 0


@dataclass(slots=True)
class Plan:
    items: list[Item] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)


# ---------- Lectura del original ----------


def _known_files(source: DataPaths) -> list[Path]:
    return [
        *(source.signals(source.main_symbol), *sorted(source.root.glob("senales_*.json"))),
        *(source.telegram_trades, source.lots, source.agents, source.odds),
        *(source.signal_history, source.telegram_history, source.telegram_messages),
    ]


def take_snapshot(source: DataPaths) -> dict[Path, bytes]:
    """Contenido de todos los archivos en un mismo momento: dos lecturas seguidas iguales. Así no se mezcla, por
    ejemplo, un resultado que ya está en el CSV con su señal aún abierta."""
    previous: dict[Path, bytes] | None = None
    for attempt in range(READ_ATTEMPTS):
        if attempt:
            time.sleep(SETTLE_SECONDS)
        try:
            current = {path: path.read_bytes() for path in _known_files(source) if path.is_file()}
        except OSError:  # justo se estaba reemplazando, o lo tiene abierto otro programa
            previous = None
            continue
        if current == previous:
            return current
        previous = current
    raise DataImportError(
        "Los datos del original no dejan de cambiar o están bloqueados. Ciérralo e inténtalo otra vez."
    )


# ---------- Qué se importa ----------


class Planner:
    """Convierte los archivos leídos. ValueError si alguno está dañado."""

    def __init__(self, source: DataPaths, target: DataPaths, symbols: Sequence[str]) -> None:
        self._source, self._target, self._symbols = source, target, symbols
        self.plan = Plan()

    def add(self, path: Path, content: bytes) -> None:
        readers: dict[Path, Callable[[bytes], None]] = {
            self._source.telegram_trades: self._telegram_trades,
            self._source.lots: self._lots,
            self._source.agents: self._agents,
            self._source.odds: self._odds,
            self._source.telegram_messages: self._messages,
            self._source.signal_history: lambda data: self._csv(data, self._target.signal_history, SIGNAL_HEADERS),
            self._source.telegram_history: lambda data: self._csv(
                data, self._target.telegram_history, TELEGRAM_HEADERS
            ),
        }
        if path in readers:
            readers[path](content)
        else:
            self._signals(path, content)

    def _notice(self, text: str) -> None:
        self.plan.notices.append(text)

    def _signals(self, path: Path, content: bytes) -> None:
        is_main = path == self._source.signals(self._source.main_symbol)
        symbol = self._source.main_symbol if is_main else path.stem.removeprefix("senales_")
        if not is_main and symbol == self._source.main_symbol:
            self._notice(f"{path.name}: no se importa; las señales de {symbol} son las de senales.json.")
            return
        raw = parse_json(content, list)
        found: dict[str, Signal] = {}
        for number, item in enumerate(raw):
            signal = _decode(
                number, item, lambda data: decode_exactly(signals.SIGNAL_CODEC, upgrade_signal(data, symbol))
            )
            if signal.symbol != symbol:
                raise ValueError(f"tiene señales de {signal.symbol} y se esperaban de {symbol}: revisa SYMBOL en .env")
            found[signal.id] = signal
        if symbol not in self._symbols:
            self._notice(f"{path.name}: {symbol} no está en SYMBOL ni en EXTRA_SYMBOLS, así que no se seguirá.")
        if abandoned := sum(map(is_abandoned, found.values())):
            self._notice(
                f"{path.name}: {abandoned} señales abiertas de M5 (anteriores a la v60) sin operación, excluidas."
            )
        kept = signals.prune(signal for signal in found.values() if not is_abandoned(signal))
        self._notice_trimmed(path.name, len(raw) - abandoned - len(kept))
        self._warn_open(path.name, sum(bool(s.ticket) and s.outcome is None for s in kept))
        if unvalued := sum(s.outcome is not None and not s.logged and (s.pnl is None or s.lot is None) for s in kept):
            self._notice(f"{path.name}: {unvalued} señales terminadas sin valorar en dinero ni pasar al CSV.")
        self._add_records(path.name, self._target.signals(symbol), len(raw), kept, signals.SignalRepository)

    def _telegram_trades(self, content: bytes) -> None:
        raw = parse_json(content, list)
        found: dict[str, TelegramTrade] = {}
        for number, item in enumerate(raw):
            trade = _decode(number, item, lambda data: decode_exactly(telegram_trades.TRADE_CODEC, data))
            found[trade.id] = trade
        kept = telegram_trades.prune(found.values())
        target = self._target.telegram_trades
        self._notice_trimmed(target.name, len(raw) - len(kept))
        self._warn_open(target.name, sum(t.status == "open" for t in kept))
        if sending := sum(t.status == "executing" for t in kept):
            self._notice(f"ATENCIÓN: {target.name}: {sending} órdenes enviándose; comprueba en MetaTrader si entraron.")
        self._add_records(target.name, target, len(raw), kept, telegram_trades.TelegramTradeRepository)

    def _notice_trimmed(self, name: str, count: int) -> None:
        if count:
            self._notice(f"{name}: {count} señales repetidas o terminadas que pasan del límite guardado, excluidas.")

    def _warn_open(self, name: str, count: int) -> None:
        if count:
            self._notice(
                f"ATENCIÓN: {name}: {count} operaciones ABIERTAS. Los dos bots las gestionarían a la vez: no pongas el "
                "nuevo en modo operar mientras el original esté en marcha."
            )

    def _add_records(
        self, name: str, target: Path, found: int, kept: list[Any], repository: Callable[[Path], Any]
    ) -> None:
        self.plan.items.append(
            Item(
                name=name,
                target=target,
                found=found,
                expected=kept,
                write=lambda path: repository(path).save(kept),
                read=lambda path: repository(path).load(),
                count=len(kept),
                excluded=found - len(kept),
            )
        )

    def _lots(self, content: bytes) -> None:
        target, main = self._target.lots, self._target.main_symbol
        lots, invalid = read_lots(parse_json(content, dict), main)
        if invalid:
            self._notice(f"{target.name}: {invalid} lotajes no válidos, excluidos.")

        def write(path: Path) -> None:
            repository = LotRepository(path, main)
            for symbol, lot in lots.items():
                repository.set(symbol, lot)

        def read(path: Path) -> dict[str, float | None]:
            repository = LotRepository(path, main)
            return {symbol: repository.get(symbol) for symbol in lots}

        self.plan.items.append(Item(target.name, target, len(lots) + invalid, lots, write, read, len(lots), invalid))

    def _agents(self, content: bytes) -> None:
        target = self._target.agents
        settings, were_on = read_agents(parse_json(content, dict), self._symbols)
        if were_on:
            self._notice(f"{target.name}: estaban encendidos y se importan apagados: {', '.join(were_on)}.")
        known = {symbol: tp for symbol, tp in settings.close_at_all.items() if symbol in self._symbols}
        if excluded := len(settings.close_at_all) - len(known):
            self._notice(f"{target.name}: «cerrar todo en» de {excluded} símbolos que no se operan, excluido.")
        kept = AgentSettings(settings.enabled, known)
        self.plan.items.append(
            Item(
                name=target.name,
                target=target,
                found=len(kept.enabled) + len(settings.close_at_all),
                expected=kept,
                write=lambda path: AgentRepository(path).save(kept),
                read=lambda path: AgentRepository(path).load(self._symbols),
                count=len(kept.enabled) + len(known),
                excluded=excluded,
            )
        )

    def _odds(self, content: bytes) -> None:
        target = self._target.odds
        raw = parse_json(content, dict)
        if not all(ticket.isdecimal() for ticket in raw):
            raise ValueError("hay tickets que no son un número")
        odds = {
            ticket: _decode(number, item, lambda data: decode_exactly(ODDS_CODEC, data))
            for number, (ticket, item) in enumerate(raw.items())
        }

        def read(path: Path) -> dict[str, TradeOdds | None]:
            repository = OddsRepository(path)
            return {ticket: repository.get(int(ticket)) for ticket in odds}

        self.plan.items.append(
            Item(
                name=target.name,
                target=target,
                found=len(raw),
                expected=odds,
                write=lambda path: write_json(path, {ticket: ODDS_CODEC.encode(o) for ticket, o in odds.items()}),
                read=read,
                count=len(odds),
            )
        )

    def _messages(self, content: bytes) -> None:
        target = self._target.telegram_messages
        messages = parse_messages(content)
        if messages != parse_json(content, list):
            raise ValueError("no se conservarían todos los campos de los mensajes")
        self.plan.items.append(
            Item(
                name=target.name,
                target=target,
                found=len(messages),
                expected=messages,
                write=lambda path: write_json(path, messages, ensure_ascii=False),
                read=load_messages,
                count=len(messages),
            )
        )

    def _csv(self, content: bytes, target: Path, headers: Sequence[str]) -> None:
        rows, is_current = read_csv(content, headers)
        if not is_current:
            self._notice(
                f"{target.name}: tiene otras columnas. Se guarda aparte, sin cambios, y se empieza un histórico nuevo."
            )
            target = target.with_stem(target.stem + OLD_FORMAT_SUFFIX)
            found = len(rows) - 1
        else:
            rows, found = [list(headers), *rows], len(rows)

        def write(path: Path) -> None:
            with replacing(path) as temporary:
                temporary.write_bytes(encode_rows(rows, bom=True))

        def read(path: Path) -> list[list[str]]:
            body, is_current = read_csv(path.read_bytes(), headers)
            return [list(headers), *body] if is_current else body

        self.plan.items.append(Item(target.name, target, found, rows, write, read, found))


def _decode[T](number: int, raw: object, decode: Callable[[dict[str, Any]], T]) -> T:
    """Al fallar dice qué registro es por su posición, sin enseñar su contenido."""
    if not isinstance(raw, dict):
        raise ValueError(f"registro {number}: no es un objeto")
    try:
        return decode(raw)
    except ValueError as error:
        raise ValueError(f"registro {number}: {_explain(error)}") from None


def _explain(error: ValueError) -> str:
    """El motivo sin los valores leídos, que Pydantic incluye en su mensaje."""
    return describe(error) if isinstance(error, ValidationError) else str(error)


def build_plan(source: DataPaths, target: DataPaths, symbols: Sequence[str]) -> Plan:
    snapshot = take_snapshot(source)
    if not snapshot:
        raise DataImportError(f"No hay datos del bot original en {source.root}")
    planner = Planner(source, target, symbols)
    for path, content in snapshot.items():
        try:
            planner.add(path, content)
        except ValueError as error:
            raise DataImportError(f"{path.name} no se puede importar: {_explain(error)}") from None
    if missing := [path.name for path in _known_files(source) if path not in snapshot]:
        planner.plan.notices.append(f"No están en el original: {', '.join(missing)}. ¿Cambiaste su ruta en su .env?")
    return planner.plan


# ---------- Escritura en el destino ----------


def _existing_data(target: DataPaths) -> list[Path]:
    """Los datos que ya hay en el destino, sin las copias de importaciones anteriores."""
    if not target.root.is_dir():
        return []
    candidates = [*target.root.glob("*.json"), *target.records.glob("*.json"), *target.records.glob("*.csv")]
    return sorted([*candidates, *target.records.glob("*.xlsx")])


def _write_excel(paths: DataPaths) -> None:
    """Regenera los dos libros con el histórico importado."""
    summary = DailyExcel(paths.daily_all, paths.daily_operated, CURRENCY).update(
        SignalHistory(paths.signal_history), date.today()
    )
    if not summary.saved:
        raise DataImportError(summary.message)


def mismatches(plan: Plan, located: Callable[[Path], Path]) -> list[str]:
    """Archivos que, releídos, no dan lo mismo que se leyó del original."""
    return [
        item.name
        for item in plan.items
        if not (path := located(item.target)).is_file() or item.read(path) != item.expected
    ]


def _move_all(moves: Iterable[tuple[Path, Path]]) -> None:
    """Mueve los archivos. Si uno falla, deshace los anteriores."""
    done: list[tuple[Path, Path]] = []
    try:
        for origin, destination in moves:
            destination.parent.mkdir(parents=True, exist_ok=True)
            os.replace(origin, destination)
            done.append((origin, destination))
    except OSError as error:
        for origin, destination in reversed(done):
            os.replace(destination, origin)
        raise DataImportError(
            f"No se pudo escribir en el destino ({error.strerror}). ¿Hay algún archivo abierto?"
        ) from None


def apply_plan(plan: Plan, target: DataPaths) -> Path | None:
    """Escribe los datos y devuelve la carpeta con la copia de los que había, si los había."""
    now = f"{datetime.now():%Y%m%d-%H%M%S}"
    staging = DataPaths(target.root / f".importacion-{now}", target.main_symbol)

    def staged(path: Path) -> Path:
        return staging.root / path.relative_to(target.root)

    try:
        for item in plan.items:
            item.write(staged(item.target))
        _write_excel(staging)
        if wrong := mismatches(plan, staged):
            raise DataImportError(f"Al releerlos no coinciden: {', '.join(wrong)}")
        existing = _existing_data(target)
        backup = target.root / f"respaldo-{now}"
        written = [*(item.target for item in plan.items), target.daily_all, target.daily_operated]
        _move_all(
            [
                *((path, backup / path.relative_to(target.root)) for path in existing),
                *((staged(path), path) for path in written),
            ]
        )
    finally:
        shutil.rmtree(staging.root, ignore_errors=True)
    return backup if existing else None


# ---------- Programa ----------


def _check_target(source: Path, target: Path) -> None:
    """El destino y sus registros no pueden estar en el original, tampoco a través de un enlace."""
    for folder in (target, target / "registros"):
        resolved = folder.resolve()
        if resolved == source or source in resolved.parents:
            raise DataImportError("El destino no puede ser la carpeta del original ni estar dentro de ella.")


def _print_plan(plan: Plan) -> None:
    print(f"{'Archivo':<40}{'Origen':>8}{'Excluidas':>11}{'Destino':>9}")
    for item in plan.items:
        print(f"{item.name:<40}{item.found:>8}{item.excluded:>11}{item.count:>9}")
    for notice in plan.notices:
        print(f"- {notice}")
    print("- .env y telegram.session no se copian: configura backend/.env e inicia sesión en Telegram aparte.")


def run(source_root: Path, target_root: Path, symbols: Sequence[str], *, dry_run: bool, replace: bool) -> None:
    """Importa los datos. `symbols`: los que opera el bot nuevo, el principal primero."""
    source, target = DataPaths(source_root.resolve(), symbols[0]), DataPaths(target_root.resolve(), symbols[0])
    if not source.root.is_dir():
        raise DataImportError(f"No existe la carpeta {source.root}")
    _check_target(source.root, target.root)
    if not dry_run and not replace and _existing_data(target):
        raise DataImportError("El destino ya tiene datos. Con --replace se guarda una copia y se sustituyen.")
    plan = build_plan(source, target, symbols)
    _print_plan(plan)
    if dry_run:
        print("Simulación: no se ha escrito nada.")
        return
    backup = apply_plan(plan, target)
    if wrong := mismatches(plan, lambda path: path):
        raise DataImportError(f"Importado, pero al releerlos no coinciden: {', '.join(wrong)}")
    if backup:
        print(f"Los datos que había están en {backup}")
    print(f"Importado y comprobado en {target.root}. Los dos Excel se han regenerado.")


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Importa los datos del bot original.")
    parser.add_argument("--from", dest="source", type=Path, required=True, help="carpeta del proyecto original")
    parser.add_argument("--to", dest="target", type=Path, help="carpeta de datos (por defecto, la de DATA_DIR)")
    parser.add_argument("--dry-run", action="store_true", help="muestra qué se importaría, sin escribir nada")
    parser.add_argument("--replace", action="store_true", help="sustituye los datos del destino y guarda una copia")
    options = parser.parse_args(arguments)
    settings = get_settings()
    try:
        run(
            options.source,
            options.target or settings.data_dir,
            settings.symbols,
            dry_run=options.dry_run,
            replace=options.replace,
        )
    except (DataImportError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
