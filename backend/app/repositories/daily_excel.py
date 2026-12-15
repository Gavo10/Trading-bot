"""Resultados diarios en Excel, calculados con el histórico de posibles trades.

Dos libros con una fila por día de cierre: todas las señales, como si se hubieran ejecutado, y solo las operadas. La
hoja «Resultados diarios» se reescribe entera; las demás hojas del libro no se tocan.
"""

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet

from app.repositories.files import replacing
from app.repositories.history_csv import OPERATED, SIGNAL_TIME_FORMAT, SignalHistory

log = logging.getLogger(__name__)

SHEET = "Resultados diarios"
CHART_DAYS = 7

_HEADERS = ("Fecha", "Resultado", "Operaciones", "Ganadoras", "Perdedoras", "Sin resultado", "% acierto", "Moneda")
_WIDTHS = {"A": 14, "B": 14, "C": 13, "D": 12, "E": 12, "F": 14, "G": 11, "H": 10}


@dataclass(slots=True)
class DayTotals:
    profit: float = 0.0
    trades: int = 0
    won: int = 0
    lost: int = 0
    no_result: int = 0

    def add(self, result: str, pnl: float) -> None:
        """Una cerrada a mano cuenta como ganadora o perdedora según lo que dejó."""
        if result not in ("ganadora", "perdedora", "sin resultado"):
            result = "ganadora" if pnl > 0 else "perdedora" if pnl < 0 else "sin resultado"
        self.profit += pnl
        self.trades += 1
        self.won += result == "ganadora"
        self.lost += result == "perdedora"
        self.no_result += result == "sin resultado"


type Days = dict[date, DayTotals]


@dataclass(frozen=True, slots=True)
class DailySummary:
    """`operated`: los últimos CHART_DAYS días de las señales operadas, también los que no tienen trades. `saved` y
    `message`: si los Excel están al día."""

    operated: list[tuple[date, DayTotals]]
    currency: str
    saved: bool
    message: str


def aggregate(rows: Iterable[Mapping[str, str]], *, operated_only: bool) -> Days:
    """Suma por día de cierre. Las filas incompletas no cuentan."""
    days: Days = {}
    for row in rows:
        if operated_only and row.get("decision") not in OPERATED:
            continue
        try:
            day = datetime.strptime(row["fecha_resultado"], SIGNAL_TIME_FORMAT).date()
            pnl, result = float(row["resultado_usd"]), row["resultado"]
        except (KeyError, ValueError, TypeError):
            continue
        days.setdefault(day, DayTotals()).add(result, pnl)
    for totals in days.values():
        totals.profit = round(totals.profit, 2)
    return days


def _last_days(days: Days, today: date) -> list[tuple[date, DayTotals]]:
    dates = [today - timedelta(days=offset) for offset in range(CHART_DAYS - 1, -1, -1)]
    return [(day, days.get(day, DayTotals())) for day in dates]


def _open_sheet(path: Path) -> tuple[Workbook, Worksheet]:
    """El libro, nuevo si no existe, y su hoja de resultados vacía."""
    if path.exists():
        workbook = load_workbook(path)
    else:
        workbook = Workbook()
        workbook.remove(workbook.worksheets[0])
    sheet = next((sheet for sheet in workbook.worksheets if sheet.title == SHEET), None)
    if sheet is None:
        workbook.create_sheet(SHEET, 0)
        sheet = workbook.worksheets[0]
    else:
        sheet.delete_rows(1, sheet.max_row)
    return workbook, sheet


def _write_workbook(path: Path, days: Days, currency: str) -> None:
    workbook, sheet = _open_sheet(path)
    sheet.append(_HEADERS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    for day, totals in sorted(days.items()):
        counts = totals.trades, totals.won, totals.lost, totals.no_result
        sheet.append([day, totals.profit, *counts, totals.won / totals.trades, currency])
    for row in sheet.iter_rows(min_row=2):
        row[0].number_format = "yyyy-mm-dd"
        row[1].number_format = "#,##0.00;[Red]-#,##0.00"
        row[6].number_format = "0%"
    for column, width in _WIDTHS.items():
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A2"
    with replacing(path) as temporary:
        workbook.save(temporary)


class DailyExcel:
    def __init__(self, all_path: Path, operated_path: Path, currency: str) -> None:
        self._all_path = all_path
        self._operated_path = operated_path
        self._currency = currency
        self._written: dict[Path, Days] = {}
        self._rows: list[dict[str, str]] = []

    def update(self, history: SignalHistory, today: date) -> DailySummary:
        """Lee el histórico y guarda los Excel que cambiaron. Si no se puede leer, usa los últimos datos leídos. Con
        `saved` en False hay que volver a llamar."""
        read_error = None
        try:
            self._rows = history.read_all()
        except OSError as error:
            read_error = f"No se pudo leer {history.path.name}: {error}"
        operated = aggregate(self._rows, operated_only=True)
        books = {self._all_path: aggregate(self._rows, operated_only=False), self._operated_path: operated}
        failed = [path.name for path, days in books.items() if not self._save(path, days)]
        if failed:
            message = f"No se pudo guardar {' y '.join(failed)}: ciérralo en Excel y se guardará solo."
        else:
            names = " y ".join(path.name for path in books)
            message = read_error or f"Registro: {names} · {datetime.now():%H:%M}"
        saved = not failed and read_error is None
        return DailySummary(_last_days(operated, today), self._currency, saved, message)

    def _save(self, path: Path, days: Days) -> bool:
        if self._written.get(path) == days and path.exists():
            return True
        try:
            _write_workbook(path, days, self._currency)
        except PermissionError:
            return False
        except Exception:  # un libro dañado no debe parar el programa
            log.exception("Error al guardar %s", path.name)
            return False
        self._written[path] = days
        return True
