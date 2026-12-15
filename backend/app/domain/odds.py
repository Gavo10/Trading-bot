"""Probabilidad de éxito de un trade abierto, que se actualiza con el precio.

Éxito es llegar al siguiente TP antes que al SL que tenga la posición. Antes de TP1 equivale a no perder, porque al
tocar TP1 el SL pasa a la entrada.

- Sin ventaja, con un precio que se mueve al azar, la probabilidad de tocar antes el TP es
  distancia al SL / (distancia al SL + distancia al TP).
- La ventaja (`edge`) es lo que la estrategia acertó en su historial por encima de eso, en escala logit. Al abrir, la
  estimación es justo la histórica; luego se mueve con el precio: logit(estimación) = logit(distancias) + ventaja.
- La ventaja solo cuenta antes de TP1, que es lo que mide el historial.
"""

import math
from collections.abc import Sequence

from app.domain.models import Side

EDGE_LIMIT = 3.0  # como mucho, de 50 % a 95 % (o a 5 %): un historial raro no dispara la estimación


def _logit(p: float) -> float:
    p = min(max(p, 0.01), 0.99)
    return math.log(p / (1 - p))


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def geometric(side: Side, bid: float, ask: float, sl: float | None, tp: float | None) -> float | None:
    """Probabilidad de tocar el TP antes que el SL por las distancias. None si falta alguno de los dos."""
    if not sl or not tp:
        return None
    to_sl, to_tp = (bid - sl, tp - bid) if side == "long" else (sl - ask, ask - tp)
    if to_sl <= 0:
        return 0.0
    if to_tp <= 0:
        return 1.0
    return to_sl / (to_sl + to_tp)


def edge(historical: float | None, at_open: float | None) -> float:
    """Ventaja de la estrategia sobre las distancias, en logit. 0 si no hay historial."""
    if historical is None or at_open is None:
        return 0.0
    return max(-EDGE_LIMIT, min(EDGE_LIMIT, _logit(historical) - _logit(at_open)))


def _estimate(base: float | None, advantage: float) -> float | None:
    if base is None or base in (0.0, 1.0) or not advantage:
        return base
    return _sigmoid(_logit(base) + advantage)


def _target(tps: Sequence[float] | None, stage: int, position_tp: float | None) -> tuple[int | None, float | None]:
    """(número, precio) del TP que toca: el siguiente de la escalera, o el de la posición si ya no quedan."""
    if tps and stage < len(tps):
        return stage + 1, tps[stage]
    return None, position_tp


def live(
    side: Side,
    bid: float,
    ask: float,
    sl: float | None,
    tps: Sequence[float] | None,
    stage: int,
    position_tp: float | None,
    advantage: float,
) -> tuple[float | None, int | None]:
    """(probabilidad ahora, número del TP al que se refiere)."""
    number, price = _target(tps, stage, position_tp)
    p = _estimate(geometric(side, bid, ask, sl, price), advantage if stage == 0 else 0.0)
    return (None if p is None else round(p, 3)), number
