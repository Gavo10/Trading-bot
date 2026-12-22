"""Probabilidad de éxito al abrir cada ticket, para el historial: las señales se van recortando y esto no."""

import logging
import threading
import time
from pathlib import Path

from app.domain.models import OddsBasis, TradeOdds
from app.repositories.files import load_json, write_json
from app.repositories.records import RecordCodec

log = logging.getLogger(__name__)

ODDS_CODEC = RecordCodec(TradeOdds)


class OddsRepository:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._odds = ODDS_CODEC.decode_all(path, load_json(path, dict).items())

    def record(self, ticket: int, probability: float | None, basis: OddsBasis) -> None:
        """Solo cuenta la primera vez que se apunta un ticket."""
        if probability is None:
            return
        with self._lock:
            if str(ticket) in self._odds:
                return
            self._odds[str(ticket)] = TradeOdds(round(probability, 3), basis, int(time.time()))
            try:
                write_json(self._path, {key: ODDS_CODEC.encode(odds) for key, odds in self._odds.items()})
            except OSError:
                log.warning("No se pudo guardar %s", self._path.name)

    def get(self, ticket: int) -> TradeOdds | None:
        with self._lock:
            return self._odds.get(str(ticket))
