"""SL y TP de una operación abierta a mano cuando no se escriben: a 40 pips el SL y el TP a 1,5 veces esa distancia."""

from app.domain.broker import SymbolSpec
from app.domain.models import Side, direction

SL_PIPS = 40
REWARD_RATIO = 1.5  # TP / SL


def pip(spec: SymbolSpec) -> float:
    """Diez puntos: 0.0001 en EURUSD (5 decimales), 0.01 en el yen (3) y 0.1 en el oro (2)."""
    return spec.point * 10


def default_distances(spec: SymbolSpec) -> tuple[float, float]:
    """Distancias del SL y del TP al precio de entrada cuando no se escribe ninguno."""
    sl = SL_PIPS * pip(spec)
    return sl, sl * REWARD_RATIO


def target_for(side: Side, price: float, sl: float) -> float:
    """El TP que falta para un SL escrito: a 1,5 veces su distancia."""
    return price + direction(side) * abs(price - sl) * REWARD_RATIO


def stop_for(side: Side, price: float, tp: float) -> float:
    """El SL que falta para un TP escrito: a su distancia entre 1,5."""
    return price - direction(side) * abs(tp - price) / REWARD_RATIO
