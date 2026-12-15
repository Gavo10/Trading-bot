"""Datos inventados y utilidades que comparten el generador de referencias de archivos y sus pruebas."""

import csv
import io
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

REFERENCES_DIR = Path(__file__).parent / "storage_references"
BASE_TIME = 1_750_000_500  # 15 de junio de 2025
SYMBOLS = ("BTCUSD", "EURUSD", "XAUUSD")
MAX_STORED = 300

LOTS = (("XAUUSD", 0.02), ("EURUSD", 0.1), ("XAUUSD", 0.03))
ODDS = ((501, 0.61849, "estrategia"), (502, 0.4, "telegram"), (501, 0.9, "distancias"), (503, None, "distancias"))
AGENTS = {"patterns": True, "telegram": False, "zones": True, "auto": False}
CLOSE_AT_ALL = {"XAUUSD": 1, "BTCUSD": 3}
OTHER_SHEET = "Notas"


def signal(number: int, **changes: Any) -> dict[str, Any]:
    """Señal guardada por el original, terminada y en el CSV."""
    time = BASE_TIME + number * 900
    return {
        "id": f"M15-{time}-pullback-long",
        "symbol": "XAUUSD",
        "timeframe": "M15",
        "setup": "pullback",
        "setup_name": "Pullback en tendencia",
        "side": "long",
        "bar_time": time,
        "entry": 2650.1,
        "sl": 2645.1,
        "tp": 2675.1,
        "tps": [2655.1, 2660.1, 2675.1],
        "tp1": 2655.1,
        "stage": 1,
        "close_at": None,
        "confirm": "martillo",
        "zone": None,
        "initial": False,
        "agent": None,
        "agent_tried": [],
        "note": None,
        "probability": 0.531,
        "samples": 64,
        "status": "declined",
        "lot": 0.01,
        "outcome": "won",
        "outcome_time": time + 3600,
        "exit_price": 2656.2,
        "pnl": 6.1,
        "logged": True,
        "ticket": None,
        "open_time": None,
        "live_pnl": None,
        "created": time + 901.5,
        **changes,
    }


def many_signals() -> list[dict[str, Any]]:
    """Más terminadas de las que se conservan, desordenadas, y antiguas que no se pueden recortar."""
    finished = [signal(number * 7 % 320) for number in range(320)]
    kept: tuple[dict[str, Any], ...] = (
        {"status": "missed"},
        {"status": "accepted", "ticket": 9, "outcome": None, "logged": False},
        {"logged": False},
        {"outcome": None, "logged": False},
    )
    return [*finished[:200], *(signal(-9 - n, **changes) for n, changes in enumerate(kept)), *finished[200:]]


def trade(number: int, **changes: Any) -> dict[str, Any]:
    """Señal de Telegram guardada por el original, cerrada."""
    posted = float(BASE_TIME + number * 600)
    return {
        "id": f"-100:{number}",
        "chat_id": -100,
        "channel": "CANAL INVENTADO",
        "msg_id": number,
        "posted": posted,
        "created": posted + 1,
        "status": "closed",
        "side": "short",
        "zone": [2710.0, 2714.0],
        "sl": 2719.0,
        "tps": [2705.0, 2700.0],
        "setup_no": None,
        "reason": None,
        "ticket": 7000 + number,
        "entry": 2711.0,
        "lot": 0.01,
        "open_time": BASE_TIME,
        "stage": 2,
        "cur_sl": 2705.0,
        "cur_tp": 2700.0,
        "live_pnl": None,
        "note": None,
        "outcome": "won",
        "exit_price": 2700.0,
        "pnl": 11.0,
        "decided": posted + 2,
        "closed_at": posted + 900,
        "logged": True,
        **changes,
    }


def many_trades() -> list[dict[str, Any]]:
    finished = [trade(number * 7 % 320) for number in range(320)]
    kept = [trade(-5, status="open", outcome=None), trade(-6, status="skipped")]
    return [*finished[:100], *kept, trade(-7, status="skipped", hidden=True), *finished[100:]]


def _without(item: dict[str, Any], *names: str) -> dict[str, Any]:
    return {name: value for name, value in item.items() if name not in names}


def legacy_signals() -> list[dict[str, Any]]:
    """Señales tal como las guardaban las versiones anteriores del original."""
    ladder = ("tps", "tp1", "stage", "close_at", "confirm", "zone", "initial", "agent", "agent_tried", "note", "symbol")
    results = ("outcome", "outcome_time", "exit_price", "pnl", "logged", "lot", "ticket", "open_time", "live_pnl")
    first = [_without(signal(n), *ladder, *results, "created") for n in range(3)]
    return [
        {**first[0], "status": "won", "result_time": BASE_TIME + 5},
        {**first[1], "status": "lost", "result_time": BASE_TIME + 6},
        {**first[2], "status": "expired"},
        _without(signal(4, tp1=2655.1, setup="scalp", setup_name="Scalping 3 capas", tg_traits=["vwap"]), "tps"),
        _without(signal(5, agent="zones", agent_tried=True, ticket=42), "confirm", "close_at"),
        signal(6, agent_tried=False),
    ]


LEGACY_SIGNAL_CSV = (
    "id,fecha_senal,temporalidad,patron,direccion,lote,entrada,sl,tp,probabilidad_pct,casos,decision,resultado,"
    "precio_salida,resultado_usd,fecha_resultado,ticket_mt5\r\n"
    'M15-1,2025-06-15 10:00,M15,"Reversión RSI, vieja",largo,0.01,2650.0,2645.0,2660.0,51.2,40,rechazada,ganadora,'
    "2660.0,10.0,2025-06-15 12:00,\r\n"
)
LEGACY_TELEGRAM_CSV = (
    "id,fecha_mensaje,canal,numero,direccion,zona,sl,tps,decision,motivo,lote,ticket_mt5,entrada,tps_alcanzados,"
    "sl_final,precio_salida,resultado,resultado_usd,fecha_cierre\r\n"
    "-100:1,2025-06-15 10:00:00,CANAL Ñ,7,venta,2710.0 - 2714.0,2719.0,2705 / 2700,omitida,motivo,,,,,,,,,\r\n"
)


def daily_rows() -> list[dict[str, Any]]:
    """Señales terminadas que cubren cada decisión y resultado del Excel, en días distintos."""
    day = 86400
    cases: list[dict[str, Any]] = [
        {"outcome": "won", "pnl": 10.1},
        {"outcome": "won", "pnl": 0.2, "ticket": 11, "status": "archived"},
        {"outcome": "lost", "pnl": -5.05, "ticket": 12, "status": "archived"},
        {"outcome": "closed", "pnl": 3.0, "ticket": 13, "status": "archived"},
        {"outcome": "closed", "pnl": -3.5, "ticket": 14, "status": "archived"},
        {"outcome": "closed", "pnl": 0.0, "ticket": 15, "status": "archived"},
        {"outcome": "no_result", "pnl": 1.25, "status": "rejected"},
        {"outcome": "won", "pnl": 7.0, "status": "archived"},
        {"outcome": "lost", "pnl": -1.0, "outcome_time": None},
    ]
    return [signal(n, **{"outcome_time": BASE_TIME + n // 3 * day, **case}) for n, case in enumerate(cases)]


def dump_workbook(path: Path) -> dict[str, Any]:
    """Todo lo que se ve de un libro: hojas, valores, formatos y anchos."""
    workbook = load_workbook(path)
    return {
        sheet.title: {
            "cells": [[str(cell.value), cell.number_format, bool(cell.font.b)] for row in sheet for cell in row],
            "widths": {name: column.width for name, column in sorted(sheet.column_dimensions.items())},
            "freeze": sheet.freeze_panes,
            "size": sheet.dimensions,
        }
        for sheet in workbook.worksheets
    }


def neutral_times(content: bytes) -> bytes:
    """El CSV de Telegram con sus horas locales en segundos: así no depende de la zona horaria del equipo."""
    header, *rows = csv.reader(io.StringIO(content.decode("utf-8"), newline=""))
    for row in rows:
        for column in (header.index("fecha_mensaje"), header.index("fecha_cierre")):
            if row[column]:
                row[column] = f"@{datetime.strptime(row[column], '%Y-%m-%d %H:%M:%S').timestamp():.0f}"
    text = io.StringIO(newline="")
    csv.writer(text).writerows([header, *rows])
    return text.getvalue().encode("utf-8")
