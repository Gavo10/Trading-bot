"""Resultado por día de las señales que se operaron, calculado con las que guarda cada libro."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from app.domain.models import Signal

CHART_DAYS = 7


@dataclass(slots=True)
class DayTotals:
    profit: float = 0.0
    trades: int = 0
    won: int = 0
    lost: int = 0
    no_result: int = 0

    def add(self, signal: Signal, pnl: float) -> None:
        """Una cerrada a mano cuenta como ganadora o perdedora según lo que dejó."""
        result = signal.outcome
        if result == "closed":
            result = "won" if pnl > 0 else "lost" if pnl < 0 else "no_result"
        self.profit += pnl
        self.trades += 1
        self.won += result == "won"
        self.lost += result == "lost"
        self.no_result += result == "no_result"


def is_operated(signal: Signal) -> bool:
    """Se abrió, o se aceptó en una versión en la que aceptar no abría la operación."""
    return bool(signal.ticket) or signal.status in ("accepted", "archived")


def operated_days(signals: Iterable[Signal], today: date) -> list[tuple[date, DayTotals]]:
    """Los últimos CHART_DAYS días, por hora del servidor, también los que no tienen operaciones."""
    return operated_between(signals, today - timedelta(days=CHART_DAYS - 1), today)


def operated_between(signals: Iterable[Signal], first: date, last: date) -> list[tuple[date, DayTotals]]:
    """De `first` a `last`, ambos incluidos, por hora del servidor, también los días sin operaciones."""
    days = {first + timedelta(days=offset): DayTotals() for offset in range((last - first).days + 1)}
    for signal in signals:
        if signal.outcome is None or signal.outcome_time is None or signal.pnl is None or not is_operated(signal):
            continue
        if totals := days.get(datetime.fromtimestamp(signal.outcome_time, UTC).date()):
            totals.add(signal, signal.pnl)
    for totals in days.values():
        totals.profit = round(totals.profit, 2)
    return list(days.items())
