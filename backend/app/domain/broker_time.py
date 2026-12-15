"""Hora del servidor de Vantage: UTC+3 en el horario de verano de EE. UU. y UTC+2 el resto del año, para que su día
cierre a las 17:00 de Nueva York. Con otro broker manda el desfase medido con el último tick."""

from datetime import UTC, datetime

import numpy as np
from numpy.typing import NDArray

from app.domain.models import DAY_SECONDS

IntArray = NDArray[np.int64]


def _nth_sunday(year: int, month: int, n: int) -> datetime:
    first = datetime(year, month, 1, tzinfo=UTC)
    return first.replace(day=1 + (6 - first.weekday()) % 7 + 7 * (n - 1))


def us_dst(timestamp: int) -> bool:
    """Horario de verano de EE. UU.: del segundo domingo de marzo al primero de noviembre."""
    date = datetime.fromtimestamp(timestamp, UTC)
    return _nth_sunday(date.year, 3, 2) <= date < _nth_sunday(date.year, 11, 1)


def _vantage_offset(timestamp: int) -> int:
    return 3 if us_dst(timestamp) else 2


def utc_offsets(times: IntArray, measured_now: int | None = None) -> IntArray:
    """Horas que el servidor va por delante de UTC en cada vela. Si el desfase medido ahora no es el de Vantage, se usa
    el medido para todas."""
    if measured_now is not None and times.size and measured_now != _vantage_offset(int(times[-1])):
        return np.full(times.shape, measured_now, dtype=np.int64)
    days, positions = np.unique(times // DAY_SECONDS, return_inverse=True)
    noon = DAY_SECONDS // 2
    return np.array([_vantage_offset(int(day) * DAY_SECONDS + noon) for day in days], dtype=np.int64)[positions]
