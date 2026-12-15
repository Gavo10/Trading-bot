"""Lotaje que admite el broker."""

import math
from decimal import Decimal

from app.domain.broker import SymbolSpec

DEFAULT_LOT = 0.01


def normalize(value: float, spec: SymbolSpec) -> float:
    """Ajusta el lotaje al paso del broker. ValueError, con un mensaje para el usuario, si queda fuera de rango."""
    if not math.isfinite(value):
        raise ValueError("El lotaje debe ser un número.")
    steps = round((value - spec.volume_min) / spec.volume_step)
    decimals = max(0, -int(Decimal(str(spec.volume_step)).as_tuple().exponent))
    lot = round(spec.volume_min + steps * spec.volume_step, decimals)
    if not spec.volume_min <= lot <= spec.volume_max:
        raise ValueError(f"El lotaje debe estar entre {spec.volume_min:g} y {spec.volume_max:g}.")
    return lot


def saved_or_default(value: float | None, spec: SymbolSpec) -> float:
    """El guardado; si no vale, DEFAULT_LOT, y si el broker tampoco lo admite, su mínimo."""
    for candidate in (value, DEFAULT_LOT):
        if candidate is not None:
            try:
                return normalize(candidate, spec)
            except ValueError:
                continue
    return spec.volume_min
