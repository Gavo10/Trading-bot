"""Reglas de las órdenes que no dependen de MetaTrader: comprobaciones antes de enviar y forma de los resultados."""

from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, date, datetime, timedelta

from app.domain.broker import DAILY_GROUPS, AccountTrade, DailyGroup, DailyResults, DayResult, TradeActor
from app.domain.models import Side, direction
from app.repositories.broker.errors import OrderRejectedError

COMMENT_LENGTH = 31  # lo que admite MetaTrader

Levels = Callable[[float], tuple[float, float]]
"""SL y TP que corresponden a un precio de entrada."""


def levels_at_distance(side: Side, sl_distance: float, tp_distance: float) -> Levels:
    sign = direction(side)
    return lambda price: (price - sign * sl_distance, price + sign * tp_distance)


def fixed_levels(side: Side, sl: float, tp: float, skip_if_reached: float | None) -> Levels:
    def levels(price: float) -> tuple[float, float]:
        def reached(level: float) -> bool:
            return price >= level if side == "long" else price <= level

        if price <= sl if side == "long" else price >= sl:
            raise OrderRejectedError(f"El precio ({price:g}) ya pasó el SL de la señal ({sl:g}).")
        if skip_if_reached is not None and reached(skip_if_reached):
            raise OrderRejectedError(f"El precio ({price:g}) ya llegó al TP1 de la señal ({skip_if_reached:g}).")
        if reached(tp):
            raise OrderRejectedError(f"El precio ({price:g}) ya pasó el TP de la señal ({tp:g}).")
        return sl, tp

    return levels


def entry_levels(levels: Levels, price: float, digits: int, min_distance: float) -> tuple[float, float]:
    """SL y TP redondeados, comprobando que el broker los admite."""
    sl, tp = levels(price)
    sl, tp = round(sl, digits), round(tp, digits)
    if min(abs(price - sl), abs(tp - price)) <= min_distance:
        raise OrderRejectedError(
            f"El SL o el TP quedan demasiado cerca del precio (el broker exige al menos {min_distance:g})."
        )
    return sl, tp


def newest_first(trades: Iterable[AccountTrade]) -> list[AccountTrade]:
    """Primero las abiertas y después las cerradas, de la más reciente a la más antigua."""
    return sorted(trades, key=lambda t: (t.is_open, t.close_time or t.open_time), reverse=True)


class DailyTotals:
    """Suma resultados por día del servidor y por quién abrió la posición."""

    def __init__(self, today: date) -> None:
        self._today = today
        self._profit: dict[tuple[DailyGroup, date], float] = defaultdict(float)
        self._trades: dict[tuple[DailyGroup, date], int] = defaultdict(int)

    def see(self, timestamp: int) -> date:
        """Día de una hora del servidor, que puede ir por delante de UTC: hoy es el último día visto."""
        day = datetime.fromtimestamp(timestamp, UTC).date()
        self._today = max(self._today, day)
        return day

    def add(self, timestamp: int, opener: TradeActor | None, profit: float, *, closes: bool) -> None:
        day = self.see(timestamp)
        for group in DAILY_GROUPS:
            if group in ("all", opener):
                self._profit[group, day] += profit
                self._trades[group, day] += closes

    def last_days(self, count: int) -> DailyResults:
        return self.between(self._today - timedelta(days=count - 1), self._today)

    def between(self, first: date, last: date) -> DailyResults:
        """De `first` a `last`, ambos incluidos, también los días sin operaciones."""
        days = [first + timedelta(days=offset) for offset in range((last - first).days + 1)]
        return {
            group: [
                DayResult(day.isoformat(), round(self._profit[group, day], 2), self._trades[group, day]) for day in days
            ]
            for group in DAILY_GROUPS
        }
