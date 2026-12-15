"""Históricos en CSV: posibles trades y señales de Telegram. Una fila por señal cuando se sabe cómo terminó.

Llevan BOM para que Excel muestre bien los acentos. Excel bloquea el archivo mientras lo tiene abierto: entonces la fila
queda pendiente y se reintenta.
"""

import csv
import io
import logging
import threading
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path

from app.domain.models import Side, Signal, SignalOutcome, SignalStatus, TelegramOutcome, TelegramStatus, TelegramTrade

log = logging.getLogger(__name__)

SIGNAL_HEADERS = (
    *("id", "fecha_senal", "temporalidad", "patron", "direccion", "lote", "entrada", "sl", "tp"),
    *("probabilidad_pct", "casos", "decision", "resultado", "precio_salida", "resultado_usd"),
    *("fecha_resultado", "ticket_mt5", "simbolo"),
)
TELEGRAM_HEADERS = (
    *("id", "fecha_mensaje", "canal", "numero", "direccion", "zona", "sl", "tps", "decision", "motivo"),
    *("lote", "ticket_mt5", "entrada", "tps_alcanzados", "sl_final", "precio_salida", "resultado"),
    *("resultado_usd", "fecha_cierre", "probabilidad_pct"),
)
SIGNAL_TIME_FORMAT = "%Y-%m-%d %H:%M"
_TELEGRAM_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

_EXECUTED = "ejecutada"
OPERATED = (_EXECUTED, "aceptada")  # «aceptada»: de cuando aceptar no abría la operación
_DECISIONS: dict[SignalStatus, str] = {
    "accepted": "aceptada",
    "archived": "aceptada",
    "rejected": "rechazada",
    "missed": "no aceptada a tiempo",
    "declined": "no aceptada a tiempo",
    "dropped": "quitada (agente apagado)",
}
_RESULTS: dict[SignalOutcome, str] = {
    "won": "ganadora",
    "lost": "perdedora",
    "no_result": "sin resultado",
    "closed": "cerrada manualmente",
}
_SIDES: dict[Side, str] = {"long": "largo", "short": "corto"}

_TELEGRAM_DECISIONS: dict[TelegramStatus, str] = {
    "closed": "ejecutada",
    "skipped": "omitida",
    "expired": "sin niveles",
}
_TELEGRAM_RESULTS: dict[TelegramOutcome, str] = {"won": "TP final", "lost": "SL", "closed": "cerrada manualmente"}
_TELEGRAM_SIDES: dict[Side, str] = {"long": "compra", "short": "venta"}

type Row = Sequence[object]


def encode_rows(rows: Iterable[Row], *, bom: bool) -> bytes:
    text = io.StringIO(newline="")
    csv.writer(text).writerows(rows)
    return text.getvalue().encode("utf-8-sig" if bom else "utf-8")


def _append(path: Path, headers: Row, rows: Iterable[Row]) -> None:
    """Añade las filas en una sola escritura, para no dejar escritas solo algunas."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as file:
        is_new = file.tell() == 0
        file.write(encode_rows([headers, *rows] if is_new else rows, bom=is_new))


# ---------- Posibles trades ----------


def _server_time(seconds: int | None) -> str:
    """Hora del servidor: MetaTrader la da como si fuera UTC."""
    return "" if seconds is None else datetime.fromtimestamp(seconds, UTC).strftime(SIGNAL_TIME_FORMAT)


def _signal_row(signal: Signal) -> Row:
    if signal.outcome is None:
        raise ValueError(f"La señal {signal.id} aún no ha terminado")
    return (
        signal.id,
        _server_time(signal.bar_time),
        signal.timeframe,
        signal.setup_name,
        _SIDES[signal.side],
        signal.lot,
        signal.entry,
        signal.sl,
        signal.tp,
        "" if signal.probability is None else round(signal.probability * 100, 1),
        signal.samples,
        _EXECUTED if signal.ticket else _DECISIONS.get(signal.status, signal.status),
        _RESULTS[signal.outcome],
        signal.exit_price,
        signal.pnl,
        _server_time(signal.outcome_time),
        signal.ticket or "",
        signal.symbol,
    )


class SignalHistory:
    """Uno para todos los símbolos. Es la fuente de los Excel diarios."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.version = 0  # sube cada vez que se añaden filas
        self._warned = False
        self._lock = threading.Lock()

    def append(self, signals: Iterable[Signal]) -> bool:
        """Añade una fila por señal terminada. False si no se pudo: no se ha escrito ninguna y hay que reintentarlo."""
        rows = [_signal_row(signal) for signal in signals]
        with self._lock:
            try:
                _append(self.path, SIGNAL_HEADERS, rows)
            except OSError as error:
                if not self._warned:
                    log.warning("No se pudo escribir %s (¿abierto en Excel?): %s", self.path.name, error)
                self._warned = True
                return False
            self._warned = False
            self.version += 1
            return True

    def read_all(self) -> list[dict[str, str]]:
        """OSError si no se puede leer."""
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8-sig", newline="") as file:
            return list(csv.DictReader(file))


# ---------- Telegram ----------


def _local_time(seconds: float | None) -> str:
    return datetime.fromtimestamp(seconds).strftime(_TELEGRAM_TIME_FORMAT) if seconds else ""


def _price_range(zone: tuple[float, float] | None) -> str:
    if zone is None:
        return ""
    low, high = zone
    return f"{low}" if low == high else f"{low} - {high}"


def _result_cells(trade: TelegramTrade) -> Row:
    """TP alcanzados, SL final, precio de salida y resultado."""
    if trade.status != "closed":
        return "", "", trade.exit_price or "", ""
    result = _TELEGRAM_RESULTS[trade.outcome] if trade.outcome else ""
    return trade.stage, trade.cur_sl, trade.exit_price or "", result


def _trade_row(trade: TelegramTrade) -> Row:
    return (
        trade.id,
        _local_time(trade.posted),
        trade.channel,
        trade.setup_no or "",
        _TELEGRAM_SIDES[trade.side],
        _price_range(trade.zone),
        trade.sl or "",
        " / ".join(f"{tp:g}" for tp in trade.tps),
        _TELEGRAM_DECISIONS[trade.status],
        trade.reason or trade.fixes or "",
        trade.lot or "",
        trade.ticket or "",
        trade.entry or "",
        *_result_cells(trade),
        "" if trade.pnl is None else trade.pnl,
        _local_time(trade.closed_at),
        "" if trade.prob_open is None else round(trade.prob_open * 100),
    )


class TelegramHistory:
    """Guarda en memoria las filas que no se pudieron escribir. No tiene candado propio."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._pending: list[Row] = []
        self._warned = False

    def append(self, trade: TelegramTrade) -> bool:
        """Añade la fila de una señal cerrada, omitida o caducada, tal como está ahora. False si queda pendiente."""
        self._pending.append(_trade_row(trade))
        return self.flush()

    def flush(self) -> bool:
        """Escribe las filas pendientes, si las hay."""
        if not self._pending:
            return True
        try:
            _append(self._path, TELEGRAM_HEADERS, self._pending)
        except OSError as error:
            if not self._warned:
                log.warning("No se pudo escribir %s (¿abierto en Excel?). Se reintentará: %s", self._path.name, error)
            self._warned = True
            return False
        self._warned = False
        self._pending.clear()
        return True
