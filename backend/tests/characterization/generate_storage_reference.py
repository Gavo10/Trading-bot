"""Genera los archivos de referencia con el código del proyecto original: lo que guarda en disco.

Uso, desde `backend/`: python -m tests.characterization.generate_storage_reference <repositorio original>

Igual que `generate_reference`, extrae el commit fijado a una carpeta temporal. Los datos son inventados. No importa
`server` ni `mt5_client`: de `server` solo se toman las funciones que leen y guardan los agentes.
"""

import argparse
import ast
import importlib
import json
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, cast
from unittest.mock import patch

from openpyxl import Workbook

from tests.characterization import storage_cases as cases
from tests.characterization.generate_reference import FORBIDDEN_MODULES, extract

NOW = float(cases.BASE_TIME + 60)
SECONDS = {"M15": 900, "M30": 1800, "H1": 3600}
AGENT_NAMES = {"load_agents", "load_close_at_all", "save_agents", "AGENT_NAMES", "AGENTS_ON_BY_DEFAULT"}


@contextmanager
def _original(directory: Path) -> Iterator[SimpleNamespace]:
    """Los módulos que escriben archivos. `lot_settings` solo usa un tipo de `mt5_client`, que aquí se sustituye."""
    sys.path.insert(0, str(directory))
    sys.modules["mt5_client"] = cast(ModuleType, SimpleNamespace(SymbolSpec=object))
    try:
        names = ("signal_book", "signal_history", "telegram_book", "excel_log", "lot_settings", "trade_odds", "signals")
        modules = {name: importlib.import_module(name) for name in names}
        if any(Path(str(module.__file__)).resolve().parent != directory.resolve() for module in modules.values()):
            raise RuntimeError("Algún módulo no se ha cargado del commit extraído")
        if found := [name for name in FORBIDDEN_MODULES if name in sys.modules]:
            raise RuntimeError(f"No se debe importar: {', '.join(found)}")
        yield SimpleNamespace(**modules)
    finally:
        sys.path.remove(str(directory))
        del sys.modules["mt5_client"]


def _write(path: Path, content: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def _book(original: SimpleNamespace, path: Path, history: Path) -> Any:
    csv_file = original.signal_history.SignalHistoryCSV(history)
    return original.signal_book.SignalBook(path, csv_file, 0.01, 2, 100.0, SECONDS, "XAUUSD")


def _signals(original: SimpleNamespace, output: Path) -> None:
    """Recorre el ciclo de una señal con cada final posible."""
    book = _book(original, output / "senales.json", output / "historial_senales.csv")
    start = cases.BASE_TIME
    levels = {"long": (2650.123, 2645.0, (2655.2, 2660.3, 2675.4)), "short": (2650.0, 2655.0, (2645.0, 2640.0, 2625.0))}
    zone = {"tf": "H4", "kind": "ob", "start": start - 99000, "bottom": 2648.001, "top": 2651.999}
    stats = {("pullback", "long"): (33, 64), ("ob", "short"): (7, 11)}

    def add(number: int, setup: str, side: str, timeframe: str = "M15", *, initial: bool = False) -> str:
        entry, sl, tps = levels[side]
        extra: dict[str, Any] = {"zone": zone} if setup in ("ob", "fvg") else {"confirm": "envolvente alcista"}
        bar_time = start + number * SECONDS[timeframe]
        made = original.signals.Setup(setup, side, entry, sl, tps[-1], tps=tps, **extra)
        book._add(timeframe, {"time": bar_time}, made, stats, initial)
        return f"{timeframe}-{bar_time}-{setup}-{side}"

    def fill(ticket: int, side: str, volume: float) -> dict[str, Any]:
        entry, sl, tps = levels[side]
        return {
            "ticket": ticket,
            "entry": entry + 0.5,
            "sl": sl + 0.5,
            "tp": tps[-1] + 0.5,
            "volume": volume,
            "time": start + 1234,
        }

    def closed(outcome: str, price: float, pnl: float) -> dict[str, Any]:
        return {"open": False, "outcome": outcome, "time": start + 7000, "exit_price": price, "pnl": pnl}

    add(1, "pullback", "long")
    add(2, "rsi", "short", "H1", initial=True)
    running = add(3, "ob", "short", "M30")
    book.take_for_agent(("ob", "fvg"), 0.0, agent="zones")
    book.take_for_agent(None, 0.0, agent="auto")
    book.mark_executed(running, fill(101, "short", 0.03), "zones")
    book.set_close_at(running, 1, auto=True)
    book.update_position(running, {"open": True, "sl": 2654.0, "tp": 2625.5, "profit": 6.3})
    book.update_odds(running, 2648.0, 2648.2)
    book.set_note(running, "TP1: el SL está en la entrada (señal de «prueba»)")
    closing = add(4, "breakout", "long")
    book.mark_executed(closing, fill(102, "long", 0.01))
    book.set_stage(closing, 1, "TP1")
    book.mark_closing(closing)
    for number, final in ((5, ("won", 2675.9, 25.4)), (6, ("lost", 2645.5, -5.0)), (7, ("closed", 2651.0, 0.0))):
        signal_id = add(number, "pullback", "long")
        book.mark_executed(signal_id, fill(100 + number, "long", 0.02), "auto")
        book.update_position(signal_id, closed(*final))
    endings = (("rejected", "won"), ("declined", "lost"), ("dropped", "no_result"), ("missed", "won"))
    for number, (status, outcome) in enumerate(endings, 8):
        item = book._signals[add(number, "fvg", "long")]
        book._resolve(item, outcome, start + 9000 + number * 60, 2655.2)
        item["status"] = status
    book._log_resolved()
    book._save()


def _telegram(original: SimpleNamespace, output: Path) -> None:
    book = original.telegram_book.TelegramBook(output / "telegram_senales.json", output / "historial_telegram.csv", 2)
    sell = "7. GOLD SELL SETUP\nGold Sell Zone 2710 - 2714\nSL 2719\nTP1 2705\nTP2 2700\nTP3 2695.5"
    typo = "Gold Sell Zone 2724-320\nSL 2729\nTP1 2719\nTP2 2714"
    channel = "CANAL INVENTADO · Ñ 🥇"
    start = float(cases.BASE_TIME)

    def receive(number: int, text: str, *, enabled: bool = True, at: float = start) -> str:
        book.on_message(-1001, channel, number, text, at, enabled, at + 1)
        return f"-1001:{number}"

    def execute(key: str, ticket: int) -> None:
        fill = {"ticket": ticket, "entry": 2711.0, "sl": 2719.0, "tp": 2695.5, "volume": 0.02, "time": int(start) + 5}
        book.mark_executed(key, fill, 0.25)

    receive(1, "Gold Buy Zone", at=start - 2000)  # caduca
    receive(2, sell, enabled=False, at=start - 2000)  # omitida y oculta
    book.sweep(NOW)
    running = receive(3, sell)
    execute(running, 201)
    book.set_stage(running, 1, 2711.0, 2695.5)
    book.set_close_at(running, 2)
    book.update_live(running, {"profit": 4.5, "sl": 2711.0, "tp": 2700.0})
    for number, (outcome, price, pnl) in enumerate(
        (("won", 2695.5, 31.0), ("lost", 2719.0, -16.0), ("closed", 2710.0, 0.0)), 4
    ):
        key = receive(number, typo if number == 5 else sell)
        execute(key, 200 + number)
        book.close(key, {"outcome": outcome, "exit_price": price, "pnl": pnl})
    book.mark_closing(running)
    receive(8, sell)  # enviándose
    receive(9, sell, enabled=False)  # omitida, aún visible
    receive(10, "GOLD BUY ZONE 2650 - 2646\nSL 2660\nTP1 2655\nTP2 2665")  # espera una corrección
    book._save()
    path = output / "historial_telegram.csv"
    path.write_bytes(cases.neutral_times(path.read_bytes()))


def _settings(original: SimpleNamespace, source: Path, output: Path) -> None:
    for symbol, lot in cases.LOTS:
        original.lot_settings.save(output / "ajustes.json", symbol, lot, symbol == "XAUUSD")
    odds = original.trade_odds.OddsLog(output / "probabilidades.json")
    for ticket, probability, basis in cases.ODDS:
        odds.record(ticket, probability, basis)
    state = SimpleNamespace(agents=cases.AGENTS, close_at_all=cases.CLOSE_AT_ALL)
    namespace: dict[str, Any] = {
        "json": json,
        "AGENTS_FILE": output / "agentes.json",
        "app": SimpleNamespace(state=state),
    }
    tree = ast.parse((source / "server.py").read_text(encoding="utf-8"))
    tree.body = [node for node in tree.body if _defined_name(node) in AGENT_NAMES]
    exec(compile(tree, "server.py", "exec"), namespace)
    namespace["save_agents"]()
    if (namespace["load_agents"](), namespace["load_close_at_all"](set(cases.SYMBOLS))) != (
        cases.AGENTS,
        cases.CLOSE_AT_ALL,
    ):
        raise RuntimeError("El original no lee lo mismo que guarda")


def _defined_name(node: ast.stmt) -> str | None:
    if isinstance(node, ast.FunctionDef):
        return node.name
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
        return node.targets[0].id
    return None


def _trimmed(original: SimpleNamespace, work: Path, output: Path) -> None:
    """Qué señales quedan, y en qué orden, cuando hay más de las que se conservan."""
    work.mkdir()
    (work / "senales.json").write_text(json.dumps(cases.many_signals()), encoding="utf-8")
    (work / "telegram.json").write_text(json.dumps(cases.many_trades()), encoding="utf-8")
    _book(original, work / "senales.json", work / "senales.csv")._save()
    original.telegram_book.TelegramBook(work / "telegram.json", work / "telegram.csv", 2)._save()
    saved = {name: json.loads((work / f"{name}.json").read_text(encoding="utf-8")) for name in ("senales", "telegram")}
    _write(output / "recortadas.json", {name: [item["id"] for item in items] for name, items in saved.items()})


def _legacy(original: SimpleNamespace, output: Path) -> None:
    output.mkdir()
    path = output / "senales.json"
    path.write_text(json.dumps(cases.legacy_signals()), encoding="utf-8")
    (output / "historial_senales.csv").write_bytes(cases.LEGACY_SIGNAL_CSV.encode("utf-8-sig"))
    (output / "historial_telegram.csv").write_bytes(cases.LEGACY_TELEGRAM_CSV.encode("utf-8-sig"))
    _book(original, path, output / "historial_senales.csv")._save()
    original.telegram_book.TelegramBook(output / "sin_telegram.json", output / "historial_telegram.csv", 2)


def _excel(original: SimpleNamespace, work: Path, output: Path) -> None:
    """Un libro nuevo y otro que ya tenía la hoja de resultados y una más."""
    work.mkdir()
    history = original.signal_history.SignalHistoryCSV(work / "historial.csv")
    history.append(cases.daily_rows())
    paths = work / "todas.xlsx", work / "operadas.xlsx"
    existing = Workbook()
    existing.worksheets[0].title = cases.OTHER_SHEET
    existing.worksheets[0]["A1"] = "se conserva"
    existing.create_sheet("Resultados diarios")["A40"] = "se borra"
    existing.save(paths[1])
    summary = original.excel_log.DailySummary(*paths, "USD").update(
        history, date.fromtimestamp(cases.BASE_TIME + 86400)
    )
    content = {path.stem: cases.dump_workbook(path) for path in paths}
    _write(output / "excel.json", {**content, "operated": summary["operated"], "currency": summary["currency"]})


def generate(repository: Path, output: Path) -> None:
    for path in sorted(output.rglob("*"), reverse=True):
        path.rmdir() if path.is_dir() else path.unlink()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tradebot-original-") as temporary:
        source = Path(temporary) / "original"
        source.mkdir()
        extract(repository, source)
        with _original(source) as original, patch.object(time, "time", lambda: NOW):
            _signals(original, output)
            _telegram(original, output)
            _settings(original, source, output)
            _trimmed(original, Path(temporary) / "recorte", output)
            _legacy(original, output / "anteriores")
            _excel(original, Path(temporary) / "excel", output)


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera los archivos de referencia con el código original.")
    parser.add_argument("repository", type=Path, help="carpeta del repositorio original")
    parser.add_argument("--output", type=Path, default=cases.REFERENCES_DIR)
    arguments = parser.parse_args()
    generate(arguments.repository, arguments.output)
    for path in sorted(arguments.output.rglob("*.*")):
        sys.stdout.write(f"{path.relative_to(arguments.output)}: {path.stat().st_size / 1024:.1f} KB\n")


if __name__ == "__main__":
    main()
