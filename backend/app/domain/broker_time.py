"""Hora del servidor de Vantage: UTC+3 en el horario de verano de EE. UU. y UTC+2 el resto del año, para que su día
cierre a las 17:00 de Nueva York. Con otro broker manda el desfase medido con el último tick."""

from datetime import UTC, datetime

import numpy as np
from numpy.typing import NDArray

from app.domain.models import DAY_SECONDS

IntArray = NDArray[np.int64]

HOUR_SECONDS = 3600
_MAX_TICK_AGE = 600


def _nth_sunday(year: int, month: int, n: int) -> datetime:
    first = datetime(year, month, 1, tzinfo=UTC)
    return first.replace(day=1 + (6 - first.weekday()) % 7 + 7 * (n - 1))


def us_dst(timestamp: int) -> bool:
    """Horario de verano de EE. UU.: del segundo domingo de marzo al primero de noviembre."""
    date = datetime.fromtimestamp(timestamp, UTC)
    return _nth_sunday(date.year, 3, 2) <= date < _nth_sunday(date.year, 11, 1)


def _vantage_offset(timestamp: int) -> int:
    return 3 if us_dst(timestamp) else 2


def measure_offset(tick_time: int, now: float) -> int | None:
    """Horas que el servidor va por delante de UTC según su último tick. None si el tick no es reciente."""
    hours = round((tick_time - now) / HOUR_SECONDS)
    is_recent = abs(tick_time - now - hours * HOUR_SECONDS) < _MAX_TICK_AGE
    return hours if is_recent and -12 <= hours <= 14 else None


def current_offset(now: float, measured: int | None) -> int:
    """El medido o, con el mercado cerrado, el de Vantage."""
    return _vantage_offset(int(now)) if measured is None else measured


def server_clock(now: float, measured: int | None) -> int:
    """Hora actual del servidor."""
    return int(now) + current_offset(now, measured) * HOUR_SECONDS


def to_utc(server_time: int, now: float, measured: int | None) -> int:
    """Instante real de una hora del servidor. Con Vantage se usa su horario en esa fecha; si lo medido ahora no es lo
    suyo, lo medido."""
    if measured is None or measured == _vantage_offset(int(now)):
        return server_time - _vantage_offset(server_time) * HOUR_SECONDS
    return server_time - measured * HOUR_SECONDS


def utc_offsets(times: IntArray, measured_now: int | None = None) -> IntArray:
    """Horas que el servidor va por delante de UTC en cada vela. Si el desfase medido ahora no es el de Vantage, se usa
    el medido para todas."""
    if measured_now is not None and times.size and measured_now != _vantage_offset(int(times[-1])):
        return np.full(times.shape, measured_now, dtype=np.int64)
    days, positions = np.unique(times // DAY_SECONDS, return_inverse=True)
    noon = DAY_SECONDS // 2
    return np.array([_vantage_offset(int(day) * DAY_SECONDS + noon) for day in days], dtype=np.int64)[positions]
