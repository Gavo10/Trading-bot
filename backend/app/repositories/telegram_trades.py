"""Señales de Telegram y sus operaciones, en JSON."""

import logging
from collections.abc import Iterable
from pathlib import Path

from app.domain.models import VISIBLE_TRADES, TelegramTrade
from app.repositories.files import load_json, write_json
from app.repositories.records import RecordCodec

log = logging.getLogger(__name__)

MAX_STORED = 300  # señales terminadas que se conservan

TRADE_CODEC = RecordCodec(
    TelegramTrade,
    optional=(
        *("text", "fixes", "prob_edge", "prob_open", "prob_target", "prob_live"),
        *("close_at", "close_at_auto", "closing", "hidden", "opening", "final_tp"),
    ),
)


def _is_prunable(trade: TelegramTrade) -> bool:
    return trade.status not in VISIBLE_TRADES or trade.hidden


def prune(trades: Iterable[TelegramTrade]) -> list[TelegramTrade]:
    """Las que se ven y las MAX_STORED terminadas más recientes, en el orden en que estaban."""
    trades = list(trades)
    finished = sorted(filter(_is_prunable, trades), key=lambda t: t.posted, reverse=True)
    recent = {t.id for t in finished[:MAX_STORED]}
    return [t for t in trades if not _is_prunable(t) or t.id in recent]


class TelegramTradeRepository:
    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> list[TelegramTrade]:
        """Tal como se guardaron. Una que siga en «executing» se cortó al enviar la orden: no se sabe si entró."""
        items = load_json(self._path, list)
        return list(TRADE_CODEC.decode_all(self._path, ((str(n), raw) for n, raw in enumerate(items))).values())

    def save(self, trades: Iterable[TelegramTrade]) -> list[TelegramTrade]:
        """Guarda las que se conservan y las devuelve. Si no se puede escribir, lo registra: siguen en memoria y se
        guardan con el siguiente cambio."""
        kept = prune(trades)
        try:
            write_json(self._path, [TRADE_CODEC.encode(trade) for trade in kept], ensure_ascii=False)
        except OSError:
            log.exception("No se pudo guardar %s", self._path.name)
        return kept
