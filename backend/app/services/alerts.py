"""Avisos de una página: lo nuevo que no está a la vista. Son las señales de los otros símbolos y, si no mira el
principal, las de Telegram. Lo que ya había al abrirla no se avisa."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from app.domain.lifecycle import AUTO_REMOVE_SECONDS
from app.domain.models import Signal, TelegramTrade

SECONDS = 20
MIN_SECONDS = 5
MAX_TELEGRAM_AGE = 300  # una señal más vieja, por ejemplo al recuperar la conexión, no se avisa


@dataclass(frozen=True, slots=True)
class Alert:
    """`ttl`: segundos que se muestra."""

    symbol: str
    item: Signal | TelegramTrade
    ttl: int


class AlertWatcher:
    """`symbol`: el que mira la página."""

    def __init__(
        self, symbol: str, main: str, signals: Mapping[str, Sequence[Signal]], trades: Sequence[TelegramTrade]
    ) -> None:
        self._symbol, self._main = symbol, main
        self._signals = {key: _ids(items) for key, items in signals.items()}
        self._trades = _ids(trades)

    def collect(
        self, signals: Mapping[str, Sequence[Signal]], trades: Sequence[TelegramTrade], now: float
    ) -> list[Alert]:
        """Los que han aparecido desde la última vez, con las listas visibles de ahora."""
        alerts = [
            Alert(symbol, signal, _signal_seconds(signal, now))
            for symbol, items in signals.items()
            for signal in items
            if symbol != self._symbol
            and signal.id not in self._signals[symbol]
            and signal.status != "missed"
            and not signal.initial
        ]
        if self._symbol != self._main:
            alerts += [
                Alert(self._main, trade, SECONDS)
                for trade in trades
                if trade.id not in self._trades and trade.status != "skipped" and now - trade.posted <= MAX_TELEGRAM_AGE
            ]
        self._signals = {key: _ids(items) for key, items in signals.items()}
        self._trades = _ids(trades)
        return alerts


def _ids(items: Iterable[Signal | TelegramTrade]) -> set[str]:
    return {item.id for item in items}


def _signal_seconds(signal: Signal, now: float) -> int:
    """Una pendiente, lo que le queda en la lista."""
    if signal.status != "pending":
        return SECONDS
    return max(MIN_SECONDS, round(AUTO_REMOVE_SECONDS - (now - (signal.created or now))))
