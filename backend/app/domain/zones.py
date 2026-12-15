"""Order Blocks (OB) y Fair Value Gaps (FVG), y las entradas que dan.

Zonas, solo con velas cerradas:
- FVG alcista: tres velas en las que el mínimo de la tercera queda por encima del máximo de la primera. La zona es ese
  hueco sin negociar; los menores que FVG_MIN_ATR × ATR se ignoran.
- OB alcista: cuando una vela cierra por encima del último máximo relevante (un máximo con SWING_BARS velas a cada lado
  que no lo superan), la vela con el mínimo más bajo entre ese máximo y la ruptura, de donde salió el impulso.
- Las bajistas, al revés. Una zona deja de valer cuando una vela de su temporalidad cierra al otro lado.

Solo cuentan las que pasan al menos MIN_CHECKS filtros al formarse (los OB tienen los tres primeros; los FVG, los
cinco):
1. Liquidez: en las LIQ_BARS velas previas al impulso el precio perforó un mínimo relevante de las LIQ_LOOKBACK
   anteriores, donde están los stops (un máximo, en una bajista).
2. Participantes: la vela más fuerte del impulso tiene al menos PARTICIPATION veces el volumen normal.
3. Nodo de alto volumen: en el perfil de las PROFILE_BARS velas hasta la zona, hecho con las velas finas de
   VOLUME_SOURCE, algún nivel de la zona está entre el HVN_SHARE con más volumen.
4. Volumen en el hueco: el medio de sus niveles es al menos GAP_VOLUME veces el del nivel mediano.
5. Big trades: alguna vela fina del desplazamiento tiene al menos BIG_TRADE veces el volumen medio del perfil.
El volumen es el «tick volume» de MetaTrader: el broker no da el real del oro ni el tamaño de cada operación.

Entradas (`entries`), en las temporalidades de CONFIRM_BARS y con zonas de ZONE_TIMEFRAMES: el precio vuelve por primera
vez a una zona vigente y, en las velas siguientes, una cierra a favor más allá de los extremos de las STRUCTURE_BARS
anteriores. Se entra a su cierre, salvo que el spread sea alto (se espera otra vela) o que el riesgo hasta el extremo
del retroceso pase de MAX_RISK_ATR × ATR (el precio ya se alejó).
"""

from bisect import bisect_left, bisect_right
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from operator import ge, gt, le, lt

from app.domain import exits, indicators, patterns
from app.domain.models import DAY_SECONDS, TIMEFRAME_SECONDS, Bar, Setup, Side, Zone, ZoneKind
from app.domain.results import PublicZone

ZONE_DAYS = {"M1": 3, "M15": 10, "M30": 10, "H1": 20, "H4": 40}  # días de zonas que se dibujan
WARMUP_BARS = 200  # velas de más para el ATR y los extremos previos a la primera zona
ZONE_TIMEFRAMES = ("H1", "H4")  # zonas en las que busca entradas el agente...
AGENT_DAYS = 10  # ... mientras tengan como mucho 10 días
SWING_BARS = 3
FVG_MIN_ATR = 0.25
CONFIRM_BARS = {"M15": 8, "M30": 6}  # velas para confirmar tras el toque: 2 y 3 horas
STRUCTURE_BARS = {"M15": 3, "M30": 3}
SL_BUFFER_ATR = 0.2
MIN_RISK_ATR = 0.5  # un SL más ajustado lo saltaría el ruido
MAX_RISK_ATR = 4.0
SETUPS: tuple[ZoneKind, ...] = ("ob", "fvg")

MIN_CHECKS = 2
# Las de H1 y H4 salen de M15: con M5, las de H4 pasarían del máximo de barras de MetaTrader.
VOLUME_SOURCE = {"M1": "M1", "M15": "M5", "M30": "M5", "H1": "M15", "H4": "M15"}
LIQ_LOOKBACK = 50
LIQ_BARS = 10
VOL_AVG_BARS = 20  # volumen normal: media de las 20 velas anteriores
PARTICIPATION = 1.5
PROFILE_BARS = 50
PROFILE_BINS = 50  # niveles de precio del perfil
HVN_SHARE = 0.3
GAP_VOLUME = 1.0
BIG_TRADE = 2.0
KIND_NAMES: dict[ZoneKind, str] = {"ob": "Order Block", "fvg": "FVG"}

_RANK = {"H4": 2, "H1": 1}
_PROFILE_CHECKS: dict[ZoneKind, int] = {"ob": 1, "fvg": 3}
_CHUNK = 256


def setup_name(kind: ZoneKind, tf: str) -> str:
    return f"{KIND_NAMES[kind]} {tf}"


def chart_bars(tf: str) -> int:
    """Velas que hacen falta para las zonas de los últimos ZONE_DAYS días de `tf`."""
    return ZONE_DAYS[tf] * DAY_SECONDS // TIMEFRAME_SECONDS[tf] + WARMUP_BARS


def source_bars(tf: str, count: int) -> int | None:
    """Velas finas que cubren `count` velas de `tf` y su perfil de volumen. None si son las mismas."""
    source = VOLUME_SOURCE[tf]
    if source == tf:
        return None
    return (count + PROFILE_BARS + 1) * (TIMEFRAME_SECONDS[tf] // TIMEFRAME_SECONDS[source])


# ---------- Filtros ----------


class _Liquidity:
    """Extremos relevantes aún sin barrer y velas que barrieron alguno. "long": mínimos perforados, la liquidez que
    precede a una subida; "short": máximos perforados."""

    def __init__(self) -> None:
        self._lows: list[tuple[int, float]] = []
        self._highs: list[tuple[int, float]] = []
        self._sweeps: dict[Side, list[int]] = {"long": [], "short": []}

    def add_high(self, index: int, price: float) -> None:
        self._highs.append((index, price))

    def add_low(self, index: int, price: float) -> None:
        self._lows.append((index, price))

    def update(self, i: int, bar: Bar) -> None:
        """Apunta lo que barre la vela `i` y olvida los extremos demasiado antiguos."""
        low, high, oldest = bar.low, bar.high, i - LIQ_LOOKBACK
        if any(low < price for _, price in self._lows):
            self._sweeps["long"].append(i)
        if any(high > price for _, price in self._highs):
            self._sweeps["short"].append(i)
        self._lows = [(k, price) for k, price in self._lows if k >= oldest and low >= price]
        self._highs = [(k, price) for k, price in self._highs if k >= oldest and high <= price]

    def swept(self, side: Side, first: int, last: int) -> bool:
        found = self._sweeps[side]
        return bisect_left(found, first) < bisect_right(found, last)


class _Volume:
    """Volumen de las velas de la zona y de las finas del perfil."""

    def __init__(self, bars: Sequence[Bar], fine: Sequence[Bar], step: int, fine_step: int) -> None:
        self._bars, self._fine, self._step, self._fine_step = bars, fine, step, fine_step
        self._volumes = [b.volume for b in bars]
        self._fine_times = [b.time for b in fine]
        self._fine_volumes = [b.volume for b in fine]

    def participation(self, impulse: range, before: int) -> bool:
        """La vela más fuerte de `impulse` supera el volumen normal de las velas anteriores a `before`."""
        if before < VOL_AVG_BARS or not impulse:
            return False
        normal = sum(self._volumes[before - VOL_AVG_BARS : before]) / VOL_AVG_BARS
        return normal > 0 and max(self._volumes[k] for k in impulse) >= PARTICIPATION * normal

    def _fine_range(self, start: int, end: int) -> range | None:
        """Velas finas que abren en [start, end), o None si no cubren todo el tramo."""
        times = self._fine_times
        if not times or times[0] > start or times[-1] < end - self._fine_step:
            return None
        return range(bisect_left(times, start), bisect_left(times, end))

    def profile_checks(self, kind: ZoneKind, first: int, last: int, bottom: float, top: float) -> int:
        """Filtros del perfil de volumen que pasa la zona formada por las velas first..last. 0 si las velas finas no
        cubren el tramo."""
        if last + 1 < PROFILE_BARS:
            return 0
        end = self._bars[last].time + self._step
        window = self._fine_range(self._bars[last + 1 - PROFILE_BARS].time, end)
        impulse = self._fine_range(self._bars[first].time, end)
        if window is None or impulse is None or len(window) < 2 or not impulse:
            return 0
        profile = self._profile(window, bottom, top)
        if profile is None:
            return 0
        zone, filled = profile
        passed = int(max(zone) >= filled[int((1 - HVN_SHARE) * (len(filled) - 1))])
        if kind == "fvg":
            total = sum(self._fine_volumes[window.start : window.stop])
            strongest = max(self._fine_volumes[impulse.start : impulse.stop])
            passed += sum(zone) / len(zone) >= GAP_VOLUME * filled[len(filled) // 2]
            passed += strongest >= BIG_TRADE * total / len(window)
        return passed

    def _profile(self, window: range, bottom: float, top: float) -> tuple[list[float], list[float]] | None:
        """(volumen de los niveles de la zona, el de los niveles con volumen de menor a mayor). Cada vela fina reparte
        su volumen entre los niveles que tocó. None si el precio no se movió."""
        candles = self._fine[window.start : window.stop]
        lowest = min(b.low for b in candles)
        size = (max(b.high for b in candles) - lowest) / PROFILE_BINS
        if size <= 0:
            return None

        def level(price: float) -> int:
            return min(PROFILE_BINS - 1, max(0, int((price - lowest) / size)))

        profile = [0.0] * PROFILE_BINS
        for bar in candles:
            first, last = level(bar.low), level(bar.high)
            share = bar.volume / (last - first + 1)
            for n in range(first, last + 1):
                profile[n] += share
        return profile[level(bottom) : level(top) + 1], sorted(v for v in profile if v > 0)


# ---------- Zonas ----------


class _ZoneFinder:
    """Recorre las velas una a una (`update`) y guarda cada zona con el índice de la vela que la completó."""

    def __init__(self, bars: Sequence[Bar], tf: str, fine: Sequence[Bar], min_checks: int) -> None:
        self.found: list[tuple[Zone, int]] = []
        self._bars, self._tf, self._min_checks = bars, tf, min_checks
        self._step = TIMEFRAME_SECONDS[tf]
        self._atr = indicators.atr(bars, patterns.ATR_PERIOD)
        self._volume = _Volume(bars, fine, self._step, TIMEFRAME_SECONDS[VOLUME_SOURCE[tf]])
        self._liquidity = _Liquidity()
        # (índice, precio) del último extremo relevante sin romper
        self._swing_high: tuple[int, float] | None = None
        self._swing_low: tuple[int, float] | None = None

    def update(self, i: int) -> None:
        self._liquidity.update(i, self._bars[i])
        self._find_gap(i)
        self._find_swings(i)
        self._find_order_blocks(i)

    def _find_gap(self, i: int) -> None:
        """FVG entre las velas i-2 e i."""
        atr = self._atr[i]
        if i < 2 or atr is None:
            return
        first, last, min_gap = self._bars[i - 2], self._bars[i], FVG_MIN_ATR * atr
        if last.low - first.high >= min_gap:
            self._check_gap(i, "long", first.high, last.low)
        elif first.low - last.high >= min_gap:
            self._check_gap(i, "short", last.high, first.low)

    def _check_gap(self, i: int, side: Side, bottom: float, top: float) -> None:
        swept = self._liquidity.swept(side, i - 1 - LIQ_BARS, i - 1)
        checks = swept + self._volume.participation(range(i - 1, i), i - 2)
        if self._passes("fvg", checks, i - 2, i, bottom, top):
            self._add("fvg", side, bottom, top, i - 1, i)

    def _find_swings(self, i: int) -> None:
        """Al cerrar la vela `i` ya se sabe si la de SWING_BARS antes es un extremo relevante."""
        j = i - SWING_BARS
        if j < SWING_BARS:
            return
        high, low = self._bars[j].high, self._bars[j].low
        before, after = self._bars[j - SWING_BARS : j], self._bars[j + 1 : i + 1]
        if all(b.high < high for b in before) and all(b.high <= high for b in after):
            self._swing_high = (j, high)
            self._liquidity.add_high(j, high)
        if all(b.low > low for b in before) and all(b.low >= low for b in after):
            self._swing_low = (j, low)
            self._liquidity.add_low(j, low)

    def _find_order_blocks(self, i: int) -> None:
        """OB si la vela `i` cierra más allá del último extremo relevante, que así queda roto."""
        bars, close = self._bars, self._bars[i].close
        if self._swing_high and close > self._swing_high[1]:
            origin = min(range(self._swing_high[0] + 1, i), key=lambda k: bars[k].low, default=None)
            self._check_order_block(i, "long", origin)
            self._swing_high = None
        if self._swing_low and close < self._swing_low[1]:
            origin = max(range(self._swing_low[0] + 1, i), key=lambda k: bars[k].high, default=None)
            self._check_order_block(i, "short", origin)
            self._swing_low = None

    def _check_order_block(self, i: int, side: Side, origin: int | None) -> None:
        if origin is None:
            return
        bar = self._bars[origin]
        swept = self._liquidity.swept(side, origin - LIQ_BARS, origin)
        checks = swept + self._volume.participation(range(origin + 1, i + 1), origin + 1)
        if self._passes("ob", checks, origin, i, bar.low, bar.high):
            self._add("ob", side, bar.low, bar.high, origin, i)

    def _passes(self, kind: ZoneKind, checks: int, first: int, last: int, bottom: float, top: float) -> bool:
        """`checks`: filtros de liquidez y participantes que ya pasó. El perfil, más caro, solo se calcula si decide."""
        if checks >= self._min_checks:
            return True
        if checks + _PROFILE_CHECKS[kind] < self._min_checks:
            return False
        return checks + self._volume.profile_checks(kind, first, last, bottom, top) >= self._min_checks

    def _add(self, kind: ZoneKind, side: Side, bottom: float, top: float, start: int, known: int) -> None:
        time = self._bars[start].time
        zone = Zone(
            id=f"{self._tf}-{kind}-{side}-{time}",
            tf=self._tf,
            kind=kind,
            side=side,
            bottom=bottom,
            top=top,
            start=time,
            known=self._bars[known].time + self._step,
        )
        self.found.append((zone, known))


def find_zones(
    bars: Sequence[Bar],
    tf: str,
    since: int | None = None,
    fine: Sequence[Bar] | None = None,
    min_checks: int = MIN_CHECKS,
) -> list[Zone]:
    """Zonas de las velas cerradas `bars` de `tf`; con `since`, solo las que empiezan desde esa hora.

    `fine`: velas cerradas de VOLUME_SOURCE[tf] para el perfil de volumen (en M1 son las propias `bars`); si no cubren
    una zona, sus filtros del perfil no cuentan. Con `min_checks` 0 salen todas, como las vería quien las dibuja a
    ojo."""
    finder = _ZoneFinder(bars, tf, bars if VOLUME_SOURCE[tf] == tf else (fine or []), min_checks)
    for i in range(len(bars)):
        finder.update(i)

    times, closes = [b.time for b in bars], [b.close for b in bars]
    step, life = TIMEFRAME_SECONDS[tf], ZONE_DAYS[tf] * DAY_SECONDS
    kept = []
    for zone, known in finder.found:
        if since is not None and zone.start < since:
            continue
        long = zone.side == "long"
        stop = bisect_left(times, zone.start + life, known + 1)
        broken = _first_touch(closes, known + 1, stop, zone.bottom if long else zone.top, below=long, strict=True)
        kept.append(zone if broken is None else replace(zone, end=times[broken] + step))
    return kept


def _first_touch(
    values: Sequence[float], start: int, stop: int, level: float, below: bool, strict: bool = False
) -> int | None:
    """Primer índice en [start, stop) que llega a `level` por debajo (`below`) o por encima; con `strict`, que lo pasa.

    Va por bloques: la mayoría de las zonas pasan días sin que el precio vuelva."""
    extreme: Callable[[Sequence[float]], float] = min if below else max
    hit: Callable[[float, float], bool] = (lt if strict else le) if below else (gt if strict else ge)
    for first in range(start, stop, _CHUNK):
        chunk = values[first : min(first + _CHUNK, stop)]
        if hit(extreme(chunk), level):
            return next(k for k, value in enumerate(chunk, start=first) if hit(value, level))
    return None


# ---------- Entradas ----------


@dataclass(frozen=True, slots=True)
class _EntryBars:
    """Velas de la temporalidad de entrada, con lo que se consulta de ellas."""

    bars: Sequence[Bar]
    atr: Sequence[float | None]
    times: list[int]
    lows: list[float]
    highs: list[float]
    point: float
    confirm: int
    structure: int


def entries(
    bars: Sequence[Bar], atr: Sequence[float | None], zones: Sequence[Zone], timeframe: str, point: float
) -> dict[int, list[Setup]]:
    """Entradas confirmadas en las velas cerradas `bars`, por el índice de su vela de confirmación. Vacío si `timeframe`
    no es de entrada.

    Si varias zonas del mismo lado confirman en la misma vela cuenta la de mayor temporalidad y, a igualdad, el OB."""
    if timeframe not in CONFIRM_BARS or not bars or not zones:
        return {}
    market = _EntryBars(
        bars=bars,
        atr=atr,
        times=[b.time for b in bars],
        lows=[b.low for b in bars],
        highs=[b.high for b in bars],
        point=point,
        confirm=CONFIRM_BARS[timeframe],
        structure=STRUCTURE_BARS[timeframe],
    )
    best: dict[tuple[int, Side], tuple[tuple[int, bool], Setup]] = {}
    for zone in zones:
        entry = _zone_entry(market, zone) if zone.tf in ZONE_TIMEFRAMES else None
        if entry is None:
            continue
        i, setup = entry
        rank, key = (_RANK.get(zone.tf, 0), zone.kind == "ob"), (i, zone.side)
        if key not in best or rank > best[key][0]:
            best[key] = (rank, setup)

    found: dict[int, list[Setup]] = {}
    for (i, _), (_, setup) in best.items():
        found.setdefault(i, []).append(setup)
    return found


def _first_visit(market: _EntryBars, zone: Zone) -> range:
    """Velas que pueden confirmar la zona: desde su primer toque y mientras siga vigente. Vacío si no la toca."""
    long = zone.side == "long"
    life_end = zone.start + AGENT_DAYS * DAY_SECONDS
    if zone.end is not None:
        life_end = min(life_end, zone.end)
    start, stop = bisect_left(market.times, zone.known), bisect_left(market.times, life_end)
    values, level = (market.lows, zone.top) if long else (market.highs, zone.bottom)
    touch = _first_touch(values, start, stop, level, below=long)
    return range(0) if touch is None else range(touch, min(stop, touch + market.confirm + 1))


def _zone_entry(market: _EntryBars, zone: Zone) -> tuple[int, Setup] | None:
    """(vela de confirmación, señal) de la zona, o None. La primera confirmación con un spread asumible es la única
    oportunidad, dé o no señal."""
    long = zone.side == "long"
    visit = _first_visit(market, zone)
    for i in visit:
        bar, atr = market.bars[i], market.atr[i]
        if bar.close < zone.bottom if long else bar.close > zone.top:
            return None  # la zona no aguantó
        if not _breaks_structure(market, i, long):
            continue
        if atr is None:
            return None
        if patterns.affordable(bar.spread * market.point, atr):
            setup = _setup_at(market, zone, visit.start, i, atr)
            return None if setup is None else (i, setup)
    return None


def _breaks_structure(market: _EntryBars, i: int, long: bool) -> bool:
    """La vela `i` cierra a favor y más allá de los extremos de las STRUCTURE_BARS anteriores."""
    first, bar = i - market.structure, market.bars[i]
    if first < 0:
        return False
    if long:
        return bar.close > bar.open and bar.close > max(market.highs[first:i])
    return bar.close < bar.open and bar.close < min(market.lows[first:i])


def _setup_at(market: _EntryBars, zone: Zone, touch: int, i: int, atr: float) -> Setup | None:
    """Señal al cierre de la vela `i`, o None si el extremo del retroceso queda demasiado lejos. Ese riesgo solo decide
    si se entra: el SL y los TP son los de `exits.plan`."""
    levels: exits.Ladder = patterns.trade_levels(market.bars[i], atr, zone.side, market.point)
    entry = levels.entry
    if zone.side == "long":
        extreme = min(market.lows[touch : i + 1])
        risk = entry - min(extreme - SL_BUFFER_ATR * atr, entry - MIN_RISK_ATR * atr)
    else:  # el SL de una venta salta cuando sube hasta él el Ask
        extreme = max(market.highs[touch : i + 1]) + market.bars[i].spread * market.point
        risk = max(extreme + SL_BUFFER_ATR * atr, entry + MIN_RISK_ATR * atr) - entry
    if risk > MAX_RISK_ATR * atr:
        return None
    return Setup(zone.kind, zone.side, entry, levels.sl, tuple(levels.tps), zone=zone)


def public(zones: Sequence[Zone], since: int, digits: int) -> list[PublicZone]:
    """Zonas que empiezan desde `since`, para dibujarlas, de la más antigua a la más reciente. Las invalidadas no se
    envían: llenarían la gráfica."""
    visible: list[PublicZone] = [
        {
            "id": z.id,
            "tf": z.tf,
            "kind": z.kind,
            "side": z.side,
            "bottom": round(z.bottom, digits),
            "top": round(z.top, digits),
            "start": z.start,
            "end": z.end,
        }
        for z in zones
        if z.start >= since and z.end is None
    ]
    return sorted(visible, key=lambda z: (z["start"], z["id"]))
