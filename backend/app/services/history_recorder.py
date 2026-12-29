"""Guarda en un CSV las operaciones cerradas de la sección «Historial», con lo que el programa sabe de ellas."""

import asyncio
import logging
from collections.abc import Mapping
from datetime import UTC, datetime

from app.domain.broker import DailyResults
from app.repositories.broker.errors import BrokerConnectionError
from app.repositories.history_csv import HistoryFile, Row
from app.services.daily_service import DailyService
from app.services.history_service import HistoryRow, HistoryService

log = logging.getLogger(__name__)

INTERVAL = 10.0

# Los mismos textos que la página (`shared/trading/history.ts`).
_MANUAL = {
    "mobile": "Manual · celular",
    "desktop": "Manual · MetaTrader escritorio",
    "web": "Manual · web",
    "program": "Otro programa",
}
_OPENED_BY = {
    "telegram": "Telegram · FX Kings",
    "zones": "Order Blocks + FVG",
    "ict": "ICT del oro",
    "caja": "La Caja de las 9:30",
    "apertura935": "Scalping de las 9:35",
    "rsi_soporte": "RSI con soporte",
    "ema_pullback": "EMA 50 y pullback",
    "ema_pivotes": "EMA 50 y pivotes",
    "auto": "Ejecutar solas",
    "app": "Aplicación",
    **_MANUAL,
}
_CLOSED_BY = {
    "tp": "TP alcanzado",
    "sl": "SL alcanzado",
    "stopout": "Stop out (margen)",
    "app": "Aplicación (Cerrar)",
    "telegram": "Telegram · FX Kings",
    **_MANUAL,
}


def _moment(server_time: int | None) -> str:
    """Hora del servidor: MetaTrader la da como si fuera UTC."""
    return datetime.fromtimestamp(server_time, UTC).strftime("%Y-%m-%d %H:%M") if server_time else ""


def csv_row(row: HistoryRow, digits: Mapping[str, int]) -> Row:
    trade = row.trade

    def price(value: float | None) -> str:
        """0 es que no hay."""
        decimals = digits.get(trade.symbol)
        if not value:
            return ""
        return str(round(value, 5)) if decimals is None else f"{value:.{decimals}f}"

    detail = row.detail
    if detail is None and trade.opened_by == "program":
        detail = " · ".join(filter(None, (f"magic {trade.magic}", trade.comment)))
    return (
        str(trade.position),
        _moment(trade.open_time),
        trade.symbol,
        "Compra" if trade.side == "long" else "Venta",
        f"{trade.volume:.2f}",
        price(trade.entry),
        price(trade.sl),
        price(trade.tp),
        _moment(trade.close_time),
        price(trade.exit),
        f"{trade.profit:.2f}",
        "" if row.prob_open is None else f"{int(row.prob_open * 100 + 0.5)}%",
        " · ".join(filter(None, (_OPENED_BY.get(trade.opened_by, trade.opened_by), detail))),
        _CLOSED_BY.get(trade.closed_by or "", trade.closed_by or ""),
    )


class HistoryRecorder:
    """Leer todo el historial es lento: solo se hace al arrancar y cuando cambia el resultado por día."""

    def __init__(self, history: HistoryService, daily: DailyService, file: HistoryFile) -> None:
        self._history, self._daily, self._file = history, daily, file
        self._saved: DailyResults | None = None  # el resultado por día con el que se guardó la última vez
        self._previous: set[Row] = set()
        self._warned = False

    async def run(self) -> None:
        while True:
            try:
                await self.review()
            except BrokerConnectionError as error:
                log.debug("No se pudo leer el historial: %s", error)
            except Exception:
                log.exception("Error al guardar el historial")
            await asyncio.sleep(INTERVAL)

    async def review(self) -> None:
        """Una fila solo se guarda si dos lecturas seguidas la dan igual: la de una operación que se cierra mientras se
        lee puede llegar a medias."""
        report = self._daily.report
        if report is None or report.account == self._saved:
            return
        history = await self._history.read()
        rows = [csv_row(row, history.digits) for row in history.rows if not row.trade.is_open and row.trade.close_time]
        settled = [row for row in rows if row in self._previous]
        self._previous = set(rows)
        try:
            added = await asyncio.to_thread(self._file.add, reversed(settled))  # la más antigua, primero
        except OSError as error:
            if not self._warned:
                log.warning("No se pudo guardar el historial en CSV (¿abierto en Excel?). Se reintentará: %s", error)
            self._warned = True
            return
        self._warned = False
        if added:
            log.info("Historial en CSV: %d operaciones más", added)
        if len(settled) == len(rows):
            self._saved = report.account
