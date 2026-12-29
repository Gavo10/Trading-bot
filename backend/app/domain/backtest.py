"""Backtest de cada estrategia y prueba de Monte Carlo: ¿es rentable?

Backtest: las mismas reglas que en vivo, vela a vela y con el spread de cada una. Las velas de las demás temporalidades
se arman con las de M5, y los trades se simulan con las de M5, más precisas. Una posición a la vez por estrategia y
temporalidad. Las señales de Telegram se operan como lo hace su agente: a mercado al llegar el mensaje, con su SL
escalonado. Cada trade se valora en dólares con el lotaje del símbolo.

Monte Carlo, dos pruebas:
1. Remuestreo: se sacan al azar, con repetición, tantos trades como hubo, BOOTSTRAP veces. La parte que acaba en
   ganancia es la probabilidad de ganar si el futuro se parece al historial. Da también el rango del resultado y la peor
   caída esperable.
2. Contra el azar: entradas en momentos al azar a la misma hora y en la misma dirección, con la misma salida. Si el azar
   iguala o supera el resultado a menudo, las entradas no aportan nada: lo que gana lo explican la salida o la suerte.

Además el historial se parte en dos mitades: con tantas estrategias, símbolos y temporalidades, alguna puede parecer
rentable por suerte, y una que solo ganó en una racha no es fiable.

El orden en que se piden números al generador aleatorio forma parte del resultado: cambiarlo cambia las cifras.
"""

import re
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from itertools import groupby
from typing import Literal, NamedTuple

import numpy as np
from numpy.typing import NDArray

from app.domain import exits, ict, patterns, youtube, zones
from app.domain.broker_time import utc_offsets
from app.domain.models import (
    DAY_SECONDS,
    SIDES,
    TIMEFRAME_SECONDS,
    Bar,
    ChannelSignal,
    PriceSeries,
    Setup,
    SetupKind,
    Side,
    Zone,
    direction,
    hour_of,
)
from app.domain.results import Evidence, MonteCarlo, StrategyResult, Verdict
from app.domain.telegram_profile import unique_signals

BOOTSTRAP = 2000
RANDOM_RUNS = 2000
POOL = 2500  # momentos al azar que se simulan por temporalidad, en las dos direcciones
TELEGRAM_RANDOM = 100  # entradas al azar por señal de Telegram, cada una con sus propias distancias
MIN_TRADES = 30
CONFIDENCE = 0.95
MAX_BARS = {"M1": 1440, "M5": 2880}  # 1 día para Telegram y 10 para los agentes del bot
SEED = 7

_MAX_SAMPLES = 2_000_000  # números por tanda del remuestreo, para no llenar la memoria
_MIN_POOL = 5  # con menos casos a esa hora, se usan los de todo el día
_MAX_MESSAGE_GAP = 600  # segundos entre la última vela y el mensaje: con más, el mercado estaba cerrado

Gate = Literal["rentable", "no_perdedora"]  # solo lo rentable, o todo menos lo «no rentable»
FloatArray = NDArray[np.float64]
RandomPool = dict[tuple[int, Side], list[float]]  # (hora, lado): resultados en dólares


class Trade(NamedTuple):
    """Trade del backtest, en dólares. `hour`: la de la vela de la señal."""

    pnl: float
    side: Side
    hour: int
    tp1: bool
    opened: int
    closed: int


def aggregate(bars: Sequence[Bar], step: int) -> list[Bar]:
    """Velas de `step` segundos a partir de otras más finas. El spread es el de la última."""
    out = []
    for time, group in groupby(bars, key=lambda b: b.time - b.time % step):
        candles = list(group)
        out.append(
            Bar(
                time=time,
                open=candles[0].open,
                high=max(b.high for b in candles),
                low=min(b.low for b in candles),
                close=candles[-1].close,
                volume=sum(b.volume for b in candles),
                spread=candles[-1].spread,
            )
        )
    return out


# ---------- Monte Carlo ----------


class _Resampling(NamedTuple):
    p_profit: float | None = None
    p5: float | None = None
    p50: float | None = None
    p95: float | None = None
    dd95: float | None = None


def _resample(pnl: FloatArray, rng: np.random.Generator) -> _Resampling:
    count = len(pnl)
    if not count:
        return _Resampling()
    totals, drawdowns = [], []
    rows = max(1, min(BOOTSTRAP, _MAX_SAMPLES // count))
    for start in range(0, BOOTSTRAP, rows):
        sample = pnl[rng.integers(0, count, size=(min(rows, BOOTSTRAP - start), count))]
        balance = sample.cumsum(axis=1)
        peak = np.maximum(np.maximum.accumulate(balance, axis=1), 0.0)
        totals.append(balance[:, -1])
        drawdowns.append((peak - balance).max(axis=1))
    results = np.concatenate(totals)
    p5, p50, p95 = np.percentile(results, [5, 50, 95])
    return _Resampling(
        p_profit=round(float((results > 0).mean()), 3),
        p5=round(float(p5), 2),
        p50=round(float(p50), 2),
        p95=round(float(p95), 2),
        dd95=round(float(np.percentile(np.concatenate(drawdowns), 95)), 2),
    )


def montecarlo(pnl: FloatArray, random_totals: FloatArray | None, rng: np.random.Generator) -> MonteCarlo:
    """Las dos pruebas sobre el resultado de cada trade, en orden cronológico."""
    count = len(pnl)
    total = float(pnl.sum())
    resampling = _resample(pnl, rng)
    beaten = None if random_totals is None or not count else round(float((random_totals >= total).mean()), 3)
    evidence: Evidence = {
        "trades": count,
        "total": round(total, 2),
        "halves": [round(float(pnl[: count // 2].sum()), 2), round(float(pnl[count // 2 :].sum()), 2)],
        "p_profit": resampling.p_profit,
        "p_random": beaten,
    }
    return {
        **evidence,
        "avg": round(total / count, 2) if count else None,
        "win": round(float((pnl > 0).mean()), 3) if count else None,
        "p5": resampling.p5,
        "p50": resampling.p50,
        "p95": resampling.p95,
        "dd95": resampling.dd95,
        "verdict": verdict(evidence),
    }


def verdict(result: Evidence) -> Verdict:
    """Rentable: trades suficientes, gana en casi todos los remuestreos, supera al azar y gana en las dos mitades. No
    rentable: pierde en promedio. El resto, sin confirmar."""
    if result["trades"] and result["total"] <= 0:
        return "no rentable"
    return "rentable" if _objection(result) is None else "sin confirmar"


def why(result: Evidence) -> str:
    """La primera condición que no cumple para ser rentable, en palabras."""
    return _objection(result) or "es rentable"


def gate_reason(result: MonteCarlo | None, what: str, gate: Gate) -> str | None:
    """Motivo para no operar `what` según su veredicto, o None si `gate` lo deja pasar."""
    if result is None:
        return f"aún no hay backtest con Monte Carlo de {what}"
    if result["verdict"] == "rentable" or (gate == "no_perdedora" and result["verdict"] != "no rentable"):
        return None
    return f"según el backtest con Monte Carlo, {what} no es rentable: {why(result)}"


def _objection(result: Evidence) -> str | None:
    trades, total, p_random = result["trades"], result["total"], result["p_random"]
    p_profit = result["p_profit"] or 0
    if not trades:
        return "no hubo ningún trade en el historial"
    if total <= 0:
        return f"pierde en promedio ({total:+.2f} $ en {trades} trades)"
    if trades < MIN_TRADES:
        return f"solo {trades} trades (hacen falta {MIN_TRADES})"
    if p_profit < CONFIDENCE:
        return f"gana en el {p_profit:.0%} de los remuestreos (hace falta el {CONFIDENCE:.0%})"
    if p_random is None or p_random > 1 - CONFIDENCE:
        return f"entrando al azar se gana igual o más en el {(p_random or 0):.0%} de los casos"
    if min(result["halves"]) <= 0:
        return "solo ganó en una de las dos mitades del historial"
    return None


def _random_pool(
    candidates: Sequence[int],
    times: Sequence[int],
    simulate: Callable[[int, Side], float | None],
    rng: np.random.Generator,
) -> RandomPool:
    """Resultado de entrar en POOL momentos al azar, en las dos direcciones."""
    pool: RandomPool = defaultdict(list)
    if not candidates:
        return pool
    for k in rng.choice(len(candidates), size=min(POOL, len(candidates)), replace=False):
        i = candidates[int(k)]
        for side in SIDES:
            value = simulate(i, side)
            if value is not None:
                pool[(hour_of(times[i]), side)].append(value)
    return pool


def _random_totals(trades: Sequence[Trade], pool: RandomPool, rng: np.random.Generator) -> FloatArray | None:
    """Resultado total de RANDOM_RUNS estrategias al azar con las mismas horas y direcciones que `trades`."""
    if not trades or not pool:
        return None
    all_day: dict[Side, list[float]] = {side: [] for side in SIDES}
    for (_, side), values in pool.items():
        all_day[side].extend(values)
    totals = np.zeros(RANDOM_RUNS)
    for (hour, side), count in Counter((t.hour, t.side) for t in trades).items():
        same_hour = pool.get((hour, side), [])
        values = same_hour if len(same_hour) >= _MIN_POOL else all_day[side]
        if not values:
            return None
        totals += np.asarray(values)[rng.integers(0, len(values), size=(RANDOM_RUNS, count))].sum(axis=1)
    return totals


# ---------- Estrategias ----------


@dataclass(frozen=True, slots=True)
class _Account:
    """Cómo se valora un trade: dólares por unidad de precio y parte del lotaje que se cierra en cada TP."""

    value: float
    shares: list[float]


@dataclass(frozen=True, slots=True)
class _Market:
    """Las velas de una temporalidad, `bars`, y las de M5 con las que se simulan sus trades."""

    bars: Sequence[Bar]
    step: int
    point: float
    fine: PriceSeries
    fine_step: int
    account: _Account

    def _start_of(self, i: int) -> int | None:
        """Primera vela fina tras el cierre de la vela `i`, o None si hay un hueco."""
        close_time = self.bars[i].time + self.step
        k = bisect_left(self.fine.time, close_time)
        return k if k < len(self.fine.time) and self.fine.time[k] - close_time < self.step else None

    def simulate(self, i: int, levels: exits.Ladder) -> exits.TradeResult | None:
        start = self._start_of(i)
        if start is None:
            return None
        max_bars = MAX_BARS["M1" if self.fine_step <= TIMEFRAME_SECONDS["M1"] else "M5"]
        trail = exits.trail_distance(levels.entry, levels.tps[0])
        return exits.simulate(self.fine, start, levels, self.account.shares, max_bars, trail)

    def trade(self, i: int, setup: Setup) -> Trade | None:
        result = self.simulate(i, exits.Ladder(setup.side, setup.entry, setup.sl, setup.tps))
        if result is None:
            return None
        time = self.bars[i].time
        return Trade(
            pnl=result.profit * self.account.value,
            side=setup.side,
            hour=hour_of(time),
            tp1=result.stage >= 1,
            opened=time + self.step,
            closed=self.fine.time[result.last_bar] + self.fine_step,
        )


@dataclass(frozen=True, slots=True)
class _TimeframeRun:
    """Todos los trades de una temporalidad por estrategia, y el azar con el que se comparan."""

    trades: Mapping[SetupKind, list[Trade]]
    pool: RandomPool
    days: float


def _run_timeframe(market: _Market, tf: str, zone_list: Sequence[Zone], rng: np.random.Generator) -> _TimeframeRun:
    bars, point = market.bars, market.point
    ind = patterns.compute_indicators(bars)
    found = patterns.scan(bars, ind, point)
    for i, setups in zones.entries(bars, ind.atr, zone_list, tf, point).items():
        found.setdefault(i, []).extend(setups)
    trades: dict[SetupKind, list[Trade]] = defaultdict(list)
    for i, setups in sorted(found.items()):
        for setup in setups:
            trade = market.trade(i, setup)
            if trade is not None:
                trades[setup.setup].append(trade)

    atr_at = {i: atr for i in range(patterns.WARMUP, len(bars) - 1) if (atr := ind.atr[i])}

    def random_trade(i: int, side: Side) -> float | None:
        result = market.simulate(i, patterns.trade_levels(bars[i], atr_at[i], side, point))
        return None if result is None else result.profit * market.account.value

    pool = _random_pool(list(atr_at), [b.time for b in bars], random_trade, rng)
    return _TimeframeRun(trades, pool, (bars[-1].time - bars[0].time) / DAY_SECONDS)


def one_at_a_time(trades: Sequence[Trade]) -> list[Trade]:
    """Los trades que se abren con el anterior ya cerrado, en orden de apertura: en vivo hay una posición a la vez por
    estrategia, temporalidad y símbolo."""
    kept: list[Trade] = []
    for trade in sorted(trades, key=lambda t: t.opened):
        if not kept or trade.opened >= kept[-1].closed:
            kept.append(trade)
    return kept


def history_zones(m5: Sequence[Bar], m15: Sequence[Bar]) -> list[Zone]:
    """Las zonas del agente en todo el historial, calculadas como en vivo."""
    fine = {"M5": m5, "M15": m15}
    return [
        zone
        for tf in zones.ZONE_TIMEFRAMES
        for zone in zones.find_zones(
            aggregate(m5, TIMEFRAME_SECONDS[tf])[:-1], tf, fine=fine.get(zones.VOLUME_SOURCE[tf])
        )
    ]


def _strategies(tf: str) -> tuple[SetupKind, ...]:
    of_zones = zones.SETUPS if tf in zones.CONFIRM_BARS else ()
    return (*of_zones, *(patterns.active_patterns() if tf in patterns.TIMEFRAMES else ()))


def _strategy_result(kind: SetupKind, tf: str, run: _TimeframeRun, rng: np.random.Generator) -> StrategyResult:
    trades = one_at_a_time(run.trades.get(kind, []))
    pnl = np.array([t.pnl for t in trades], dtype=float)
    random_totals = _random_totals(trades, run.pool, rng)
    return {
        **montecarlo(pnl, random_totals, rng),
        "setup": kind,
        "tf": tf,
        "name": patterns.SETUP_NAMES[kind],
        "days": round(run.days),
        "tp1": round(float(np.mean([t.tp1 for t in trades])), 3) if trades else None,
    }


def run_symbol(
    m5: Sequence[Bar], point: float, contract: float, lot: float, volume_min: float, volume_step: float
) -> list[StrategyResult]:
    """Backtest y Monte Carlo de todas las estrategias de un símbolo con sus velas cerradas de M5."""
    rng = np.random.default_rng(SEED)
    account = _Account(contract * lot, exits.fractions(lot, volume_min, volume_step))
    fine = PriceSeries.from_bars(m5, point)
    fine_step = m5[1].time - m5[0].time if len(m5) > 1 else TIMEFRAME_SECONDS["M5"]
    m15 = aggregate(m5, TIMEFRAME_SECONDS["M15"])
    zone_list = history_zones(m5, m15)
    runs = {}
    for tf in dict.fromkeys((*patterns.TIMEFRAMES, *zones.CONFIRM_BARS)):
        step = TIMEFRAME_SECONDS[tf]
        bars = m15 if tf == "M15" else aggregate(m5, step)
        runs[tf] = _run_timeframe(_Market(bars[:-1], step, point, fine, fine_step, account), tf, zone_list, rng)
    return [_strategy_result(kind, tf, run, rng) for tf, run in runs.items() for kind in _strategies(tf)]


def run_ict(m1: Sequence[Bar], point: float, contract: float, lot: float, offset: int | None = None) -> StrategyResult:
    """Backtest y Monte Carlo de ICT del oro con las velas cerradas de M1, como en vivo: TP a 2R y break even en 1R, sin
    parciales ni trailing. El azar entra en la misma sesión, en la misma dirección y con el mismo riesgo."""
    rng = np.random.default_rng(SEED)
    prices, value = PriceSeries.from_bars(m1, point), contract * lot
    trades: list[Trade] = []
    found = ict.entries(m1, point, offset)
    for i, setups in sorted(found.items()):
        setup = setups[0]
        result = exits.simulate(
            prices, i + 1, exits.Ladder(setup.side, setup.entry, setup.sl, setup.tps), ict.SHARES, MAX_BARS["M1"]
        )
        if result is not None:
            trades.append(
                Trade(
                    pnl=result.profit * value,
                    side=setup.side,
                    hour=hour_of(m1[i].time),
                    tp1=result.stage >= 1,
                    opened=m1[i].time + 60,
                    closed=m1[result.last_bar].time + 60,
                )
            )
    pnl = np.array([t.pnl for t in trades], dtype=float)
    risks = [abs(setups[0].entry - setups[0].sl) for setups in found.values()]
    random_totals = _ict_random(prices, m1, offset, trades, float(np.median(risks)) if risks else 0.0, value, rng)
    return {
        **montecarlo(pnl, random_totals, rng),
        "setup": ict.SETUP,
        "tf": ict.TIMEFRAME,
        "name": ict.NAME,
        "days": round((m1[-1].time - m1[0].time) / DAY_SECONDS) if m1 else 0,
        "tp1": round(float(np.mean([t.tp1 for t in trades])), 3) if trades else None,
    }


def _ict_random(
    prices: PriceSeries,
    m1: Sequence[Bar],
    offset: int | None,
    trades: Sequence[Trade],
    risk: float,
    value: float,
    rng: np.random.Generator,
) -> FloatArray | None:
    """Total de RANDOM_RUNS estrategias que entran a mercado en momentos al azar de la sesión, con las mismas
    direcciones que `trades` y el riesgo mediano."""
    if not trades or risk <= 0:
        return None
    hours = ict.SESSION_HOURS
    session = [i for i, t in enumerate(ict.new_york(prices.time, offset)) if hours[0] <= t // 3600 % 24 < hours[1]]
    pool: dict[Side, list[float]] = {side: [] for side in SIDES}
    for k in rng.choice(len(session), size=min(POOL, len(session)), replace=False):
        i = session[int(k)]
        for side in SIDES:
            sign = direction(side)
            entry = prices.close[i] + (prices.spread[i] if side == "long" else 0.0)
            ladder = exits.Ladder(side, entry, entry - sign * risk, (entry + sign * risk, entry + sign * 2 * risk))
            result = exits.simulate(prices, i + 1, ladder, ict.SHARES, MAX_BARS["M1"])
            if result is not None:
                pool[side].append(result.profit * value)
    totals = np.zeros(RANDOM_RUNS)
    for side, count in Counter(t.side for t in trades).items():
        if not pool[side]:
            return None
        totals += np.asarray(pool[side])[rng.integers(0, len(pool[side]), size=(RANDOM_RUNS, count))].sum(axis=1)
    return totals


# ---------- Telegram ----------


def run_strategy(
    strategy: youtube.Strategy, m5: Sequence[Bar], point: float, contract: float, lot: float, offset: int | None = None
) -> StrategyResult:
    """Backtest y Monte Carlo de una estrategia de YouTube con las velas cerradas de M5 (agregadas si es de H1), como
    en vivo: un solo TP, sin parciales ni trailing, con varias abiertas a la vez y, si la tiene, cierre a su hora. El
    azar entra en las mismas horas, en la misma dirección y con el riesgo y el TP medianos."""
    step = TIMEFRAME_SECONDS[strategy.timeframe]
    bars = list(m5) if step == TIMEFRAME_SECONDS["M5"] else aggregate(m5, step)
    rng = np.random.default_rng(SEED)
    columns = youtube.Columns(bars, point, offset)
    prices, value = PriceSeries.from_bars(bars, point), contract * lot
    found = strategy.find(columns)
    trades: list[Trade] = []
    for i, setup in sorted(found.items()):
        ladder = exits.Ladder(setup.side, setup.entry, setup.sl, setup.tps)
        result = exits.simulate(prices, i + 1, ladder, (1.0,), youtube.horizon(strategy, prices.time, i, offset))
        if result is not None:
            trade = Trade(
                pnl=result.profit * value,
                side=setup.side,
                hour=hour_of(bars[i].time),
                tp1=result.stage >= 1,
                opened=bars[i].time + step,
                closed=bars[result.last_bar].time + step,
            )
            trades.append(trade)
    pnl = np.array([t.pnl for t in trades], dtype=float)
    risks = [abs(s.entry - s.sl) for s in found.values()]
    targets = [abs(s.tps[-1] - s.entry) / abs(s.entry - s.sl) for s in found.values()]
    shape = (float(np.median(risks)), float(np.median(targets))) if risks else (0.0, 0.0)
    random_totals = _strategy_random(strategy, prices, columns, trades, shape, value, offset, rng)
    return {
        **montecarlo(pnl, random_totals, rng),
        "setup": strategy.setup,
        "tf": strategy.timeframe,
        "name": strategy.name,
        "days": round((bars[-1].time - bars[0].time) / DAY_SECONDS) if bars else 0,
        "tp1": round(float(np.mean([t.tp1 for t in trades])), 3) if trades else None,
    }


def _strategy_random(
    strategy: youtube.Strategy,
    prices: PriceSeries,
    columns: youtube.Columns,
    trades: Sequence[Trade],
    shape: tuple[float, float],
    value: float,
    offset: int | None,
    rng: np.random.Generator,
) -> FloatArray | None:
    """Total de RANDOM_RUNS estrategias que entran a mercado en momentos al azar de las horas de `strategy`, con las
    mismas direcciones que `trades`, el riesgo mediano y el TP mediano (en veces el riesgo)."""
    risk, target = shape
    if not trades or risk <= 0:
        return None
    window = strategy.window
    moments = [i for i, m in enumerate(columns.minute) if window is None or window[0] <= m < window[1]]
    pool: dict[Side, list[float]] = {side: [] for side in SIDES}
    for k in rng.choice(len(moments), size=min(POOL, len(moments)), replace=False):
        i = moments[int(k)]
        for side in SIDES:
            sign = direction(side)
            entry = prices.close[i] + (prices.spread[i] if side == "long" else 0.0)
            ladder = exits.Ladder(side, entry, entry - sign * risk, (entry + sign * target * risk,))
            result = exits.simulate(prices, i + 1, ladder, (1.0,), youtube.horizon(strategy, prices.time, i, offset))
            if result is not None:
                pool[side].append(result.profit * value)
    totals = np.zeros(RANDOM_RUNS)
    for side, count in Counter(t.side for t in trades).items():
        if not pool[side]:
            return None
        totals += np.asarray(pool[side])[rng.integers(0, len(pool[side]), size=(RANDOM_RUNS, count))].sum(axis=1)
    return totals


class _ChannelTrade(NamedTuple):
    """`opened`: hora de la vela en la que llegó el mensaje; `random`: resultado de las entradas al azar."""

    pnl: float
    tp1: bool
    opened: int
    random: list[float]


def channel_name(name: str) -> str:
    """Nombre del canal sin el prefijo del proveedor ni emojis."""
    name = re.sub(r"^fx kings\s*-\s*", "", name or "", flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", name.encode("ascii", "ignore").decode()).strip(" -") or "?"


def run_telegram(
    signals: Sequence[ChannelSignal],
    m1: Sequence[Bar],
    point: float,
    contract: float,
    lot: float,
    offset: int | None = None,
) -> list[StrategyResult]:
    """Backtest y Monte Carlo de las señales de cada canal. El azar entra a la misma hora del día y con las mismas
    distancias de SL y TP de cada señal."""
    if not m1 or not signals:
        return []
    rng = np.random.default_rng(SEED)
    prices, value = PriceSeries.from_bars(m1, point), contract * lot
    bars_at: dict[int, list[int]] = defaultdict(list)
    for k in range(1, len(m1) - 1):
        bars_at[hour_of(m1[k].time)].append(k)
    ordered = sorted(unique_signals([s for s in signals if s.tps]), key=lambda s: s.utc)
    offsets = utc_offsets(np.array([s.utc for s in ordered], dtype=np.int64), offset)
    channels: dict[str, list[_ChannelTrade]] = defaultdict(list)
    for signal, hours in zip(ordered, offsets.tolist(), strict=True):
        i = _bar_at(prices.time, signal.utc + hours * 3600)
        levels = None if i is None else _market_entry(prices, i, signal)
        if i is None or levels is None:
            continue
        result = exits.simulate(prices, i + 1, levels, _only_last(levels), MAX_BARS["M1"])
        if result is None:
            continue
        picks = bars_at[hour_of(prices.time[i])]
        random = [profit * value for profit in _random_profits(prices, levels, picks, rng)]
        trade = _ChannelTrade(result.profit * value, result.stage >= 1, prices.time[i], random)
        channels[channel_name(signal.channel)].append(trade)
    return [_channel_result(name, trades, prices.time[-1], rng) for name, trades in sorted(channels.items())]


def _bar_at(times: Sequence[int], server_time: int) -> int | None:
    """Última vela de M1 cerrada antes de un mensaje, o None si el mercado estaba cerrado o no hay datos después."""
    i = bisect_right(times, server_time - TIMEFRAME_SECONDS["M1"]) - 1
    return i if 0 <= i < len(times) - 1 and server_time - times[i] < _MAX_MESSAGE_GAP else None


def _market_entry(prices: PriceSeries, i: int, signal: ChannelSignal) -> exits.Ladder | None:
    """Entrada a mercado al cierre de la vela `i`, o None si el precio (Bid) ya pasó el SL o el TP1."""
    bid, long = prices.close[i], signal.side == "long"
    if (bid <= signal.sl or bid >= signal.tps[0]) if long else (bid >= signal.sl or bid <= signal.tps[0]):
        return None
    return exits.Ladder(signal.side, bid + prices.spread[i] if long else bid, signal.sl, signal.tps)


def _only_last(levels: exits.Ladder) -> list[float]:
    """Sin parciales: toda la posición se cierra en el último TP."""
    return [0.0] * (len(levels.tps) - 1) + [1.0]


def _random_profits(
    prices: PriceSeries, levels: exits.Ladder, bars: Sequence[int], rng: np.random.Generator
) -> list[float]:
    """Resultado de TELEGRAM_RANDOM entradas en velas al azar de `bars`. Las que no llegan a saberse cuentan como 0."""
    side, entry, sl, tps = levels
    sign, shares = direction(side), _only_last(levels)
    sl_distance, tp_distances = abs(entry - sl), [abs(tp - entry) for tp in tps]
    out = []
    for k in rng.integers(0, len(bars), size=TELEGRAM_RANDOM):
        j = bars[int(k)]
        start = prices.close[j] + (prices.spread[j] if side == "long" else 0.0)
        random = exits.Ladder(side, start, start - sign * sl_distance, [start + sign * d for d in tp_distances])
        result = exits.simulate(prices, j + 1, random, shares, MAX_BARS["M1"])
        out.append(0.0 if result is None else result.profit)
    return out


def _channel_result(
    name: str, trades: Sequence[_ChannelTrade], last_time: int, rng: np.random.Generator
) -> StrategyResult:
    pnl = np.array([t.pnl for t in trades])
    random_totals = np.array([t.random for t in trades]).sum(axis=0)
    return {
        **montecarlo(pnl, random_totals, rng),
        "setup": "telegram",
        "tf": "M1",
        "name": name,
        "days": round((last_time - trades[0].opened) / DAY_SECONDS),
        "tp1": round(float(np.mean([t.tp1 for t in trades])), 3),
    }
