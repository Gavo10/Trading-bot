"""Todo lo que se saca de las velas de una temporalidad cuando cierra una."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.domain import ict, levels, patterns, watch, youtube, zones
from app.domain.broker import SymbolSpec
from app.domain.models import Bar, Setup, Zone
from app.domain.results import ChartLevels, Trend, WatchItem


@dataclass(frozen=True, slots=True)
class Analysis:
    """`found`: señales por el índice de su vela; `record`: (aciertos, casos) de cada patrón y lado; `watch`: qué
    esperan los patrones."""

    found: Mapping[int, Sequence[Setup]]
    record: dict[patterns.PatternKey, tuple[int, int]]
    watch: list[WatchItem]
    trend: Trend | None
    levels: ChartLevels


def analyze(
    closed: Sequence[Bar], timeframe: str, zone_list: Sequence[Zone], spec: SymbolSpec, *, patterns_on: bool
) -> Analysis | None:
    """None si faltan velas. Pullback, RSI y Ruptura solo se buscan en `patterns.TIMEFRAMES`; las entradas en zonas, en
    las suyas, ICT en M1 del oro y las de YouTube en las suyas. `patterns_on` solo cambia el texto de la tendencia."""
    if len(closed) < patterns.WARMUP + 2:
        return None
    ind = patterns.compute_indicators(closed)
    searching = timeframe in patterns.TIMEFRAMES
    found = dict(patterns.scan(closed, ind, spec.point)) if searching else {}
    for i, setups in zones.entries(closed, ind.atr, zone_list, timeframe, spec.point).items():
        found[i] = [*found.get(i, ()), *setups]
    if timeframe == ict.TIMEFRAME and ict.applies(spec.name):
        for i, setups in ict.entries(closed, spec.point).items():
            found[i] = [*found.get(i, ()), *setups]
    for i, setups in youtube.entries(closed, timeframe, spec.name, spec.point).items():
        found[i] = [*found.get(i, ()), *setups]
    return Analysis(
        found=found,
        record=patterns.track_record(closed, found, spec.point),
        watch=watch.waiting_for(closed, ind, spec.point, spec.digits, timeframe) if searching else [],
        trend=watch.trend(closed, ind, spec.digits, timeframe, searching and patterns_on),
        levels=levels.chart(closed, ind.atr, spec.digits),
    )
