"""Señales de un símbolo, en JSON."""

import logging
from collections.abc import Iterable
from pathlib import Path

from app.domain.daily import CHART_DAYS, is_operated
from app.domain.models import VISIBLE_SIGNALS, Signal
from app.repositories.files import load_json, write_json
from app.repositories.records import RecordCodec

log = logging.getLogger(__name__)

MAX_STORED = 300  # señales terminadas que se conservan

SIGNAL_CODEC = RecordCodec(
    Signal,
    optional=(
        *("planned", "parts", "prob_edge", "prob_open", "prob_target", "prob_live", "close_at_auto", "closing"),
        *("opening", "partial", "stop_pending", "final_tp"),
    ),
)


def _is_prunable(signal: Signal) -> bool:
    """Ya no se ve, se sabe cómo terminó y está valorada."""
    return signal.status not in VISIBLE_SIGNALS and signal.outcome is not None and signal.logged


def prune(signals: Iterable[Signal]) -> list[Signal]:
    """Las señales en curso y, detrás, las MAX_STORED terminadas más recientes y las operadas que aún salen en el
    resultado por día."""
    signals = list(signals)
    since = max((s.outcome_time or 0 for s in signals), default=0) - (CHART_DAYS + 1) * 86400
    finished = sorted(filter(_is_prunable, signals), key=lambda s: s.bar_time, reverse=True)
    charted = [s for s in finished[MAX_STORED:] if is_operated(s) and (s.outcome_time or 0) >= since]
    return [s for s in signals if not _is_prunable(s)] + finished[:MAX_STORED] + charted


class SignalRepository:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> list[Signal]:
        items = load_json(self._path, list)
        return list(SIGNAL_CODEC.decode_all(self._path, ((str(n), raw) for n, raw in enumerate(items))).values())

    def save(self, signals: Iterable[Signal]) -> list[Signal]:
        """Guarda las señales que se conservan y las devuelve. Si no se puede escribir, lo registra: siguen en memoria y
        se guardan con el siguiente cambio."""
        kept = prune(signals)
        try:
            write_json(self._path, [SIGNAL_CODEC.encode(signal) for signal in kept])
        except OSError:
            log.exception("No se pudo guardar %s", self._path.name)
        return kept
