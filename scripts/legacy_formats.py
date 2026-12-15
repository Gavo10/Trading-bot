"""Conversión de los datos del bot original, también los de sus versiones anteriores, al formato actual.

Solo transforma lo que se le pasa: no lee ni escribe archivos.
"""

import csv
import io
import math
from collections.abc import Iterable, Sequence
from typing import Any

from app.domain.models import AGENT_NAMES, AGENTS_ON_BY_DEFAULT, AgentName, AgentSettings, Signal
from app.repositories.records import RecordCodec

OBSOLETE_SIGNAL_FIELDS = ("tg_traits", "exit_at")  # el original ya no los lee
ORDER_AGENTS = ("zones", "auto")  # los que abren señales del bot


def upgrade_signal(raw: dict[str, Any], symbol: str) -> dict[str, Any]:
    """Una señal guardada por cualquier versión, con los campos y estados de ahora. Los que falten y no estén aquí toman
    el valor por defecto de `Signal`."""
    signal = {name: value for name, value in raw.items() if name not in OBSOLETE_SIGNAL_FIELDS}
    signal["symbol"] = signal.get("symbol") or symbol  # antes solo había uno
    result_time = signal.pop("result_time", None)
    signal.setdefault("outcome_time", result_time)
    if "tps" not in signal:  # las primeras escaleras solo tenían TP1 y TP2
        tp1 = signal.get("tp1")
        signal["tps"] = None if tp1 is None else [tp1, signal.get("tp")]
    if signal.get("status") in ("won", "lost"):  # eran estados, no resultados
        signal["outcome"], signal["status"] = signal["status"], "accepted"
    elif signal.get("status") == "expired":
        signal["status"] = "missed"
    if not isinstance(signal.get("agent_tried"), list):  # era sí o no, sin decir qué agente
        signal["agent_tried"] = list(ORDER_AGENTS) if signal.get("agent_tried") else []
    return signal


def is_abandoned(signal: Signal) -> bool:
    """Señal de M5 anterior a la v60, sin terminar y sin operación: ya no se sigue esa temporalidad."""
    return signal.timeframe == "M5" and signal.outcome is None and not signal.ticket


def decode_exactly[T](codec: RecordCodec[T], raw: dict[str, Any]) -> T:
    """El registro de `raw`. ValueError si no es válido o si algún dato se perdería o cambiaría."""
    record = codec.decode(raw)
    encoded = codec.encode(record)
    lost = sorted(
        name for name, value in raw.items() if encoded.get(name) != value and value is not None and value is not False
    )
    if lost or (lost := sorted(codec.unknown_fields(raw))):
        raise ValueError(f"no se conservarían los campos {', '.join(lost)}")
    return record


def read_lots(data: dict[str, Any], main_symbol: str) -> tuple[dict[str, float], int]:
    """Lotaje por símbolo y cuántos no eran válidos. "lot" es el único que había cuando solo se operaba el oro."""
    saved = data.get("lots")
    lots = dict(saved) if isinstance(saved, dict) else {}
    if "lot" in data:
        lots.setdefault(main_symbol, data["lot"])
    valid = {}
    for symbol, value in lots.items():
        try:
            lot = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(lot):
            valid[symbol] = lot
    return valid, len(lots) - len(valid)


def read_agents(data: dict[str, Any], symbols: Iterable[str]) -> tuple[AgentSettings, list[AgentName]]:
    """Los agentes, apagados los que abren operaciones, y cuáles de ellos estaban encendidos."""
    enabled = {name: bool(data.get(name, name in AGENTS_ON_BY_DEFAULT)) for name in AGENT_NAMES}
    were_on = [name for name in AGENT_NAMES if name not in AGENTS_ON_BY_DEFAULT and enabled[name]]
    saved = data.get("close_at_all")
    if not isinstance(saved, dict):
        saved = dict.fromkeys(sorted(symbols), 1) if data.get("tp1_all") else {}
    choices = {symbol: int(tp) for symbol, tp in saved.items() if tp in (1, 2, 3)}
    return AgentSettings({name: on and name not in were_on for name, on in enabled.items()}, choices), were_on


def read_csv(content: bytes, headers: Sequence[str]) -> tuple[list[list[str]], bool]:
    """Filas con las columnas de ahora, sin la cabecera. False si sus columnas son otras: entonces van todas las filas,
    con su cabecera y sin cambios. A las versiones anteriores solo les faltan columnas al final."""
    rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"), newline="")))
    if not rows:
        return [], True
    header, *body = rows
    if header != list(headers[: len(header)]):
        return rows, False
    padding = [""] * (len(headers) - len(header))
    return [row + padding for row in body], True
