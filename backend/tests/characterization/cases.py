"""Casos de referencia: qué se llama y con qué entrada.

Cada función recibe los módulos que se prueban. El generador pasa los del proyecto original; las pruebas de paridad
pasarán los nuevos y compararán el resultado con `reference.differences(reference.load(nombre), ...)`.
"""

import json
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from tests.characterization.candles import (
    DAY,
    DST_WEEK,
    H1,
    H4,
    M1,
    M5,
    M15,
    M30,
    MARKETS,
    Candle,
    Market,
    flat_candles,
    history,
    minutes,
    resample,
)
from tests.characterization.reference import fingerprint
from tests.characterization.telegram_messages import MESSAGES

SIDES = ("long", "short")
ENTRY_TIMEFRAMES = {"M15": M15, "M30": M30, "H1": H1}
ZONE_TIMEFRAMES = {"H1": H1, "H4": H4}


@dataclass(frozen=True)
class Modules:
    """Los módulos del original, o adaptadores con los mismos nombres y funciones."""

    signals: Any
    zones: Any
    levels: Any
    exits: Any
    trade_odds: Any
    watch: Any
    backtest: Any
    broker_time: Any
    telegram_parser: Any
    telegram_profile: Any


def _table(columns: Iterable[str], rows: Iterable[Any]) -> dict[str, Any]:
    return {"columns": list(columns), "rows": list(rows)}


# ---------- Pullback, RSI y Ruptura ----------

SETUP_COLUMNS = ("bar", "setup", "side", "entry", "sl", "tp", "tps", "confirm", "zone")


def _setup_rows(found: dict[int, list[Any]]) -> dict[str, Any]:
    rows = [
        (bar, s.setup, s.side, s.entry, s.sl, s.tp, s.tps, s.confirm, s.zone["id"] if s.zone else None)
        for bar, setups in sorted(found.items())
        for s in setups
    ]
    return _table(SETUP_COLUMNS, rows)


def _indicator_rows(ind: Any, count: int) -> dict[str, Any]:
    """Las primeras 80 velas, una de cada 10 y la última: son medias recursivas, un error se arrastra a las siguientes.
    La tendencia va completa, un signo por vela."""
    bars = [i for i in range(count) if i < 80 or i % 10 == 0 or i == count - 1]
    table = _table(
        ("bar", "ema_fast", "ema_slow", "rsi", "atr"),
        ((i, ind.ema_fast[i], ind.ema_slow[i], ind.rsi[i], ind.atr[i]) for i in bars),
    )
    return {**table, "trend": "".join("-0+"[value + 1] for value in ind.trend)}


def _signals_case(m: Modules, bars: list[Candle], point: float) -> dict[str, Any]:
    ind = m.signals.compute_indicators(bars)
    found = m.signals.scan(bars, ind, point)
    stats = m.signals.backtest(bars, found, point)
    return {
        "indicators": _indicator_rows(ind, len(bars)),
        "scan": _setup_rows(found),
        "scan_count_without_spread": sum(map(len, m.signals.scan(bars, ind, 0.0).values())),
        "backtest": {f"{setup} {side}": counts for (setup, side), counts in stats.items()},
    }


def signals(m: Modules) -> dict[str, Any]:
    out = {
        f"{market.name} {tf}": _signals_case(m, resample(history(market), step), market.point)
        for market in MARKETS
        for tf, step in ENTRY_TIMEFRAMES.items()
    }
    out["sin velas"] = _signals_case(m, [], 0.01)
    out["pocas velas"] = _signals_case(m, history(MARKETS[0])[:10], 0.01)
    out["precio inmóvil"] = _signals_case(m, flat_candles(90), 0.01)
    return out


# (máximo, mínimo) Bid de cada vela tras una entrada con SL y TP a 2 de distancia del precio 100
OUTCOME_PATHS = {
    "tp": [(101.0, 99.0), (102.0, 99.5)],
    "sl": [(101.0, 99.0), (100.5, 98.0)],
    "sl y tp en la misma vela": [(102.5, 97.5)],
    "nada": [(101.9, 98.1), (101.8, 98.3)],
    "a menos del spread del máximo": [(101.8, 99.0)],
    "a menos del spread del mínimo": [(101.0, 97.9)],
    "sin velas": [],
}


def signals_outcome(m: Modules) -> dict[str, Any]:
    """Qué toca primero el precio: con velas a mano y tras cada señal del historial, a TP1 y al último TP."""
    paths = {
        f"{side} | {name} | spread {spread}": m.signals.outcome(
            side,
            98.0 if side == "long" else 102.0,
            102.0 if side == "long" else 98.0,
            [
                {"time": k * M15, "open": 100.0, "high": high, "low": low, "close": 100.0, "spread": spread}
                for k, (high, low) in enumerate(path)
            ],
            0.01,
        )
        for side in SIDES
        for name, path in OUTCOME_PATHS.items()
        for spread in (0, 30)
    }
    rows = []
    for market in MARKETS:
        bars = resample(history(market), M30)
        found = m.signals.scan(bars, m.signals.compute_indicators(bars), market.point)
        for bar, setups in sorted(found.items()):
            for s in setups:
                later = bars[bar + 1 : bar + 41]
                results = [m.signals.outcome(s.side, s.sl, tp, later, market.point) for tp in (s.tps[0], s.tps[-1])]
                rows.append((market.name, bar, s.setup, s.side, *results))
    return {"paths": paths, "history": _table(("market", "bar", "setup", "side", "tp1", "tp"), rows)}


# ---------- Order Blocks y FVG ----------

ZONE_COLUMNS = ("id", "tf", "kind", "side", "bottom", "top", "start", "known", "end")
PUBLIC_COLUMNS = tuple(column for column in ZONE_COLUMNS if column != "known")


def _zone_rows(zones: list[dict[str, Any]], columns: tuple[str, ...] = ZONE_COLUMNS) -> dict[str, Any]:
    return _table(columns, ([zone[column] for column in columns] for zone in zones))


def _agent_zones(m: Modules, market: Market) -> list[dict[str, Any]]:
    fine = resample(history(market), M15)
    return [
        zone
        for tf, step in ZONE_TIMEFRAMES.items()
        for zone in m.zones.find_zones(resample(history(market), step)[:-1], tf, None, fine)
    ]


def _zones_case(m: Modules, market: Market) -> dict[str, Any]:
    found = _agent_zones(m, market)
    since = history(market)[-1]["time"] - 20 * DAY
    out = {
        "find_zones": _zone_rows(found),
        "public": _zone_rows(m.zones.public(found, since, market.digits), PUBLIC_COLUMNS),
    }
    for tf, step in ENTRY_TIMEFRAMES.items():
        bars = resample(history(market), step)
        atr = m.signals.compute_indicators(bars).atr
        out[f"entries {tf}"] = _setup_rows(m.zones.entries(bars, atr, found, tf, market.point))
    return out


def zones(m: Modules) -> dict[str, Any]:
    gold = history(MARKETS[0])
    fine, half_hour, since = gold[-5000:], resample(gold, M30)[-800:], gold[-1]["time"] - 10 * DAY
    variants = {
        "M15 since": m.zones.find_zones(resample(fine, M15), "M15", since, fine),
        "M30 since": m.zones.find_zones(resample(fine, M30), "M30", since, fine),
        "M1": m.zones.find_zones(minutes()[-1500:], "M1"),
        "M30 sin velas finas": m.zones.find_zones(half_hour, "M30"),
        "M30 sin filtros": m.zones.find_zones(half_hour, "M30", None, None, 0),
        "sin velas": m.zones.find_zones([], "H1"),
    }
    return {
        **{market.name: _zones_case(m, market) for market in MARKETS},
        "variantes": {name: _zone_rows(found) for name, found in variants.items()},
        "velas necesarias": {
            tf: [m.zones.chart_bars(tf), m.zones.source_bars(tf, m.zones.chart_bars(tf))]
            for tf in ("M1", "M15", "M30", "H1", "H4")
        },
    }


# ---------- Soportes, resistencias y Fibonacci ----------


def _windows(bars: list[Candle], size: int, count: int) -> dict[str, list[Candle]]:
    """`count` tramos de `size` velas repartidos por el historial, con el número de su última vela."""
    ends = [size + (len(bars) - size) * k // (count - 1) for k in range(count)]
    return {f"hasta {end}": bars[end - size : end] for end in ends}


def levels(m: Modules) -> dict[str, Any]:
    charts: dict[str, Any] = {}
    studies: dict[str, Any] = {}
    for market in MARKETS:
        by_tf = {tf: resample(history(market), step) for tf, step in ENTRY_TIMEFRAMES.items()}
        for tf, bars in by_tf.items():
            for label, window in _windows(bars, 700, 6).items():
                atr = m.signals.compute_indicators(window).atr
                charts[f"{market.name} {tf} {label}"] = m.levels.chart(window, atr, market.digits)
        study = m.levels.study_all({**by_tf, "pocas velas": by_tf["M15"][:200]}, market.point)
        studies[market.name] = {key: value for key, value in study.items() if key != "computed_at"}
    still = flat_candles(90)
    charts["precio inmóvil"] = m.levels.chart(still, m.signals.compute_indicators(still).atr, 2)
    charts["sin velas"] = m.levels.chart([], [], 2)
    return {"chart": charts, "study_all": studies, "parameters": m.levels.describe()}


# ---------- Salidas ----------

# (lotaje, mínimo, paso)
LOTS = (
    (0.01, 0.01, 0.01),
    (0.02, 0.01, 0.01),
    (0.03, 0.01, 0.01),
    (0.05, 0.01, 0.01),
    (0.1, 0.01, 0.01),
    (1.0, 0.01, 0.01),
    (0.3, 0.1, 0.1),
    (0.25, 0.1, 0.05),
    (0.5, 0.2, 0.1),
)
# (entrada, SL, TP)
LADDER = {"long": (100.0, 98.0, [102.0, 104.0, 110.0]), "short": (100.0, 102.0, [98.0, 96.0, 90.0])}
# (máximo, mínimo, cierre) de cada vela para una compra a 100; en una venta se reflejan alrededor de 100.
PATHS = {
    "sl": [(100.5, 99.5, 100.0), (100.2, 97.9, 98.1)],
    "sl y tp en la misma vela": [(103.0, 97.0, 102.5)],
    "tp1 y break even": [(102.5, 100.5, 102.0), (102.2, 99.8, 100.1)],
    "tp2 y vuelta a tp1": [(104.5, 100.5, 104.0), (104.2, 101.5, 101.8)],
    "todos los tp": [(102.5, 100.1, 102.1), (104.5, 102.2, 104.1), (110.5, 104.3, 110.0)],
    "todos los tp en una vela": [(111.0, 99.0, 110.5)],
    "trailing": [(102.5, 100.1, 102.4), (103.9, 102.0, 103.8), (103.8, 100.5, 100.7), (101.0, 99.0, 99.5)],
    "se acaba el plazo": [(100.5, 99.5, 100.2), (100.6, 99.7, 100.4), (100.7, 99.6, 100.3), (100.6, 99.7, 100.4)],
    "faltan velas": [(100.5, 99.5, 100.2), (100.6, 99.7, 100.4)],
}
PATH_MAX_BARS = 4


def _path_results(m: Modules, side: str) -> dict[str, Any]:
    entry, sl, tps = LADDER[side]
    out = {}
    for name, path in PATHS.items():
        bars = path if side == "long" else [(200 - low, 200 - high, 200 - close) for high, low, close in path]
        high, low, close = (list(column) for column in zip(*bars, strict=True))
        for spread, trail in ((0.0, None), (0.0, 3.0), (0.15, None), (0.15, 3.0)):
            costs, shares = [spread] * len(path), [1 / 3] * 3
            result = m.exits.simulate(high, low, close, costs, 0, side, entry, sl, tps, shares, PATH_MAX_BARS, trail)
            out[f"{side} | {name} | spread {spread} | trailing {trail}"] = result
    return out


def _history_exits(m: Modules, market: Market) -> dict[str, Any]:
    """Operaciones repartidas por el historial; las últimas, demasiado recientes para conocer su resultado."""
    bars = history(market)
    high, low, close = ([bar[key] for bar in bars] for key in ("high", "low", "close"))
    spread = [bar["spread"] * market.point for bar in bars]
    atr = m.signals.compute_indicators(bars).atr
    shares = m.exits.fractions(market.lot, 0.01, 0.01)
    rows = []
    for start in [*range(100, len(bars) - 1, 601), len(bars) - 5]:
        for side in SIDES:
            entry = close[start - 1]
            sl, tps = m.exits.plan(side, entry, atr[start - 1] * 3)
            for trail in (None, m.exits.trail_distance(entry, tps[0])):
                result = m.exits.simulate(high, low, close, spread, start, side, entry, sl, tps, shares, 500, trail)
                rows.append((start, side, trail is not None, result))
    return _table(("start", "side", "trail", "result"), rows)


def _reached(function: Callable[..., int]) -> list[Any]:
    """TP alcanzados con cada precio, partiendo de cada escalón; el spread distingue Bid de Ask."""
    bids = (89.7, 89.8, 89.9, 95.8, 97.8, 97.9, 100.0, 101.9, 102.0, 104.0, 109.9, 110.0)
    return [
        (side, stage, bid, function(side, LADDER[side][2], stage, bid, bid + 0.2))
        for side in SIDES
        for stage in range(4)
        for bid in bids
    ]


def exits(m: Modules) -> dict[str, Any]:
    prices = ((2650.37, 4.21), (1.08123, 0.00087))
    stops = ((99.0, 100.0), (100.0, 99.0))
    return {
        "parameters": m.exits.describe(),
        "plan": [(side, *price, m.exits.plan(side, *price)) for side in SIDES for price in prices],
        "parts": [(lots, m.exits.parts(*lots)) for lots in LOTS],
        "parts de dos": [(lots, m.exits.parts(*lots, 2)) for lots in LOTS],
        "fractions": [(lots, m.exits.fractions(*lots)) for lots in (*LOTS, (0.0, 0.01, 0.01))],
        "stop_after": [
            (side, stage, m.exits.stop_after(*LADDER[side], stage)) for side in SIDES for stage in range(-1, 5)
        ],
        "reached": _reached(m.exits.reached),
        "trail_distance": [(tp1, m.exits.trail_distance(100.0, tp1)) for tp1 in (102.0, 97.5)],
        "trail_stop": [(side, m.exits.trail_stop(side, 105.5, 3.25)) for side in SIDES],
        "tighter": [(side, pair, m.exits.tighter(side, *pair)) for side in SIDES for pair in stops],
        "simulate": {**_path_results(m, "long"), **_path_results(m, "short")},
        "simulate historial": {market.name: _history_exits(m, market) for market in MARKETS},
    }


# ---------- Probabilidad ----------


def _live_rows(m: Modules, side: str) -> list[Any]:
    _, sl, tps = LADDER[side]
    return [
        (side, bid, stage, advantage, m.trade_odds.live(side, bid, bid + 0.2, sl, tps, stage, tps[-1], advantage))
        for bid in (97.5, 98.0, 99.0, 100.0, 101.3, 102.0, 103.0)
        for stage in (0, 1, 3)
        for advantage in (-0.8, 0.0, 1.5)
    ]


def _geometric_rows(m: Modules, side: str) -> list[Any]:
    _, sl, tps = LADDER[side]
    bids = (97.5, 97.8, 98.0, 99.0, 100.0, 101.3, 101.8, 102.0, 103.0)
    return [(side, bid, m.trade_odds.geometric(side, bid, bid + 0.2, sl, tps[0])) for bid in bids]


def trade_odds(m: Modules) -> dict[str, Any]:
    odds = m.trade_odds
    chances = (None, 0.0, 0.2, 0.5, 0.73, 1.0)
    missing = ((None, 102.0), (98.0, None), (0.0, 102.0))
    return {
        "geometric": [*_geometric_rows(m, "long"), *_geometric_rows(m, "short")],
        "geometric sin niveles": [odds.geometric("long", 100.0, 100.2, sl, tp) for sl, tp in missing],
        "edge": [(past, start, odds.edge(past, start)) for past in chances for start in chances],
        "live": [*_live_rows(m, "long"), *_live_rows(m, "short")],
        "live sin escalera": [odds.live("long", 100.0, 100.2, 98.0, None, 0, tp, 0.4) for tp in (104.0, None)],
    }


# ---------- Qué esperan los agentes ----------


def _watch_case(m: Modules, bars: list[Candle], market: Market, tf: str) -> dict[str, Any]:
    ind = m.signals.compute_indicators(bars)
    return {
        "patterns": m.watch.patterns(bars, ind, market.point, market.digits, tf),
        "trend": m.watch.trend(bars, ind, market.digits, tf),
        "trend sin patrones": m.watch.trend(bars, ind, market.digits, tf, False),
    }


def _before_rsi_entry(m: Modules, market: Market, tf: str) -> dict[str, list[Candle]]:
    """Tramos que acaban justo antes de una entrada de RSI: con el patrón dado y a falta de la confirmación."""
    bars = resample(history(market), ENTRY_TIMEFRAMES[tf])
    found = m.signals.scan(bars, m.signals.compute_indicators(bars), market.point)
    ends = [bar for bar, setups in sorted(found.items()) if bar >= 300 and any(s.setup == "rsi" for s in setups)]
    return {f"antes de RSI {end}": bars[end - 300 : end] for end in ends}


def watch(m: Modules) -> dict[str, Any]:
    out = {
        f"{market.name} {tf} {label}": _watch_case(m, bars, market, tf)
        for market in MARKETS
        for tf, step in ENTRY_TIMEFRAMES.items()
        for label, bars in {
            **_windows(resample(history(market), step), 300, 14),
            **_before_rsi_entry(m, market, tf),
        }.items()
    }
    out["pocas velas"] = _watch_case(m, resample(history(MARKETS[0]), M15)[:40], MARKETS[0], "M15")
    return out


# ---------- Backtest ----------

VERDICT_BASE = {"trades": 40, "total": 120.0, "p_profit": 0.97, "halves": [50.0, 70.0], "p_random": 0.02}
VERDICT_CHANGES: dict[str, dict[str, Any]] = {
    "rentable": {},
    "justo en los límites": {"trades": 30, "p_profit": 0.95, "p_random": 0.05},
    "sin trades": {"trades": 0, "total": 0.0, "p_profit": None, "halves": [0.0, 0.0], "p_random": None},
    "pierde": {"total": -3.0},
    "total cero": {"total": 0.0},
    "pocos trades": {"trades": 29},
    "remuestreo bajo": {"p_profit": 0.94},
    "no supera al azar": {"p_random": 0.06},
    "sin prueba del azar": {"p_random": None},
    "pierde en una mitad": {"halves": [-5.0, 125.0]},
}
# (apertura, cierre): desordenados, encadenados y solapados
INTERVALS = ((500, 900), (0, 300), (100, 200), (300, 400), (350, 600), (900, 950), (900, 1000))


def telegram_setups() -> list[dict[str, Any]]:
    """Señales inventadas de tres canales: válidas, repetidas, con el precio ya pasado y fuera del historial."""
    bars = minutes()
    channels = ("FX Kings - 🥇 ORO  Alfa", "Canal inventado Beta ✨", "")
    setups: list[dict[str, Any]] = []
    for k in range(150):
        bar = bars[60 + k * (len(bars) - 1600) // 150]
        side = 1 if k % 3 else -1
        first = -1.0 if k % 10 == 9 else 1.5 + k % 4  # -1: el precio ya pasó el TP1
        hours = 3 if bar["time"] >= DST_WEEK + 3 * DAY else 2
        setup = {
            "side": side,
            "sl": round(bar["close"] - side * (4 + k % 5), 2),
            "tps": [round(bar["close"] + side * (first + 2.5 * n), 2) for n in range(2 + k % 3)],
            "utc": bar["time"] + M1 - hours * H1,
            "channel": channels[k % 7 % 3],
        }
        setups.append(setup)
        if k % 11 == 0:
            setups.append({**setup, "utc": setup["utc"] + 1})
    setups.append({**setups[0], "tps": []})
    setups.append({**setups[0], "utc": DST_WEEK - 30 * DAY})
    return setups[::-1]


def _aggregates(m: Modules, market: Market) -> dict[str, Any]:
    out = {}
    for tf, step in {**ENTRY_TIMEFRAMES, "H4": H4}.items():
        bars = m.backtest.aggregate(history(market), step)
        out[tf] = {"count": len(bars), "sha256": fingerprint(bars), "last": bars[-1]}
    return out


def backtest(m: Modules) -> dict[str, Any]:
    verdicts = {name: {**VERDICT_BASE, **change} for name, change in VERDICT_CHANGES.items()}
    setups = telegram_setups()
    return {
        "aggregate": {market.name: _aggregates(m, market) for market in MARKETS},
        "run_symbol": {
            market.name: m.backtest.run_symbol(history(market), market.point, market.contract, market.lot, 0.01, 0.01)
            for market in MARKETS
        },
        "run_telegram": m.backtest.run_telegram(setups, minutes(), 0.01, 100.0, 0.01),
        "run_telegram con desfase medido": m.backtest.run_telegram(setups, minutes(), 0.01, 100.0, 0.01, 1),
        "run_telegram sin datos": [
            m.backtest.run_telegram([], minutes(), 0.01, 100.0, 0.01),
            m.backtest.run_telegram(setups, [], 0.01, 100.0, 0.01),
        ],
        "one_at_a_time": m.backtest.one_at_a_time([{"t_in": start, "t_out": end} for start, end in INTERVALS]),
        "verdict": {
            name: [result, m.backtest.verdict(result), m.backtest.why(result)] for name, result in verdicts.items()
        },
    }


# ---------- Hora del broker ----------

DST_EDGES = {
    "enero 2026": 1_767_571_200,
    "marzo 2026, un segundo antes": 1_772_927_999,
    "marzo 2026, cambio": 1_772_928_000,
    "julio 2026": 1_783_000_000,
    "noviembre 2026, un segundo antes": 1_793_491_199,
    "noviembre 2026, cambio": 1_793_491_200,
    "marzo 2027, un segundo antes": 1_804_982_399,
    "marzo 2027, cambio": 1_804_982_400,
}


def broker_time(m: Modules) -> dict[str, Any]:
    times = np.array(list(DST_EDGES.values()), dtype=np.int64)
    ranges = {"todo": times, "hasta el verano": times[:4], "sin horas": times[:0]}
    return {
        "us_dst": {name: [time, m.broker_time.us_dst(time)] for name, time in DST_EDGES.items()},
        "utc_offsets": {
            f"{name} | medido {measured}": m.broker_time.utc_offsets(part, measured)
            for name, part in ranges.items()
            for measured in (None, 0, 2, 3)
        },
    }


# ---------- Telegram ----------


def telegram_parser(m: Modules) -> dict[str, Any]:
    parser = m.telegram_parser
    return {
        "parse": {name: [text, parser.parse(text)] for name, text in MESSAGES.items()},
        "targets": [(side, stage, parser.targets(side, *LADDER[side], stage)) for side in SIDES for stage in range(5)],
        "reached": _reached(parser.reached),
    }


# ---------- Perfil de Telegram ----------

PROFILE_PARAMETERS = ("TRAITS", "STYLE_Z", "RANDOM_PER_SIGNAL", "HORIZON", "ZONE_DAYS", "SWING")
PROFILE_INDICATORS = ("atr", "vwap", "m5_ema20", "m5_ema50", "m5_adx", "utc_hour", "prev_swing_low", "prev_swing_high")
PROFILE_SETUP = ("utc", "side", "zone", "sl", "tp1", "tps", "channel")


def _utc(server_time: int) -> int:
    """Hora UTC de una hora del servidor de las velas de M1, que cruzan el cambio de hora."""
    return server_time - (3 if server_time >= DST_WEEK + 3 * DAY else 2) * H1


def _profile_setup(bar: Candle, side: int, distance: float) -> dict[str, Any]:
    close = bar["close"]
    tps = [round(close + side * distance * n, 2) for n in (1, 2, 3)]
    return {
        "key": f"canal:{bar['time']}",
        "utc": _utc(bar["time"] + M1) + 20,
        "side": side,
        "zone": [round(close - 0.5, 2), round(close + 0.5, 2)],
        "sl": round(close - side * distance * 1.3, 2),
        "tp1": tps[0],
        "tps": tps,
        "channel": "Canal inventado",
    }


def profile_setups(with_momentum: int = 1) -> list[dict[str, Any]]:
    """Señales inventadas a favor del impulso (en contra, con -1) y casi siempre por la mañana, para que el perfil tenga
    un estilo. Con repetidas, recientes sin resultado, en fin de semana y fuera del historial."""
    bars = minutes()
    setups = []
    for i in range(200, len(bars) - 1, 83):
        change = bars[i]["close"] - bars[i - 15]["close"]
        morning = 7 <= _utc(bars[i]["time"]) // H1 % 24 < 12
        if change and (morning or i % 5 == 0):
            setups.append(_profile_setup(bars[i], with_momentum if change > 0 else -with_momentum, 2.0 + i % 4))
    setups += [_profile_setup(bars[-20], side, 40.0) for side in (1, -1)]
    repeated = [{**setup, "utc": setup["utc"] // 900 * 900 + 5} for setup in setups[::9]]
    closed = {**setups[0], "utc": _utc(DST_WEEK + 3 * DAY - 5 * H1)}
    return [*setups, *repeated, closed, {**setups[0], "utc": DST_WEEK - 30 * DAY}]


def _book_items() -> list[dict[str, Any]]:
    """Señales como las guarda el agente de Telegram: completas y a medias."""
    item = {
        "chat_id": -100,
        "msg_id": 7,
        "posted": 1_772_700_000.75,
        "side": "long",
        "zone": [2650.5, 2646.0],
        "sl": 2640,
        "tps": [2655, 2660.5],
        "channel": "Canal inventado",
    }
    sale = {**item, "msg_id": 8, "side": "short", "zone": [2650, 2650], "sl": 2660.5, "tps": [2645], "channel": None}
    return [item, sale, *({**item, key: None} for key in ("zone", "sl", "tps", "posted"))]


def _stored_messages() -> list[dict[str, Any]]:
    """El historial de mensajes: desordenado y con dos ediciones de una misma señal."""
    messages = [
        {
            "canal": "Canal inventado" if k % 2 else None,
            "id": k,
            "fecha": datetime.fromtimestamp(DST_WEEK + k * 1000, UTC).isoformat(),
            "texto": text,
        }
        for k, text in enumerate(MESSAGES.values())
    ]
    edited = {**messages[0], "fecha": datetime.fromtimestamp(DST_WEEK + 500, UTC).isoformat()}
    return [edited, *reversed(messages)]


def _setups_from_file(m: Modules) -> Any:
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "mensajes.json"
        path.write_text(json.dumps(_stored_messages()), encoding="utf-8")
        return m.telegram_profile.setups_from_messages(path)


def _profile_indicators(m: Modules, m1: list[Candle], m5: list[Candle]) -> dict[str, Any]:
    ind = m.telegram_profile.indicators(m1, m5)
    rows = [i for i in range(len(m1)) if i < 40 or i % 37 == 0 or i == len(m1) - 1]
    values = [[float(ind[key][i]) for key in PROFILE_INDICATORS] for i in rows]
    return _table(
        ("bar", *PROFILE_INDICATORS),
        ((i, *(None if np.isnan(x) else x for x in row)) for i, row in zip(rows, values, strict=True)),
    )


def telegram_profile(m: Modules) -> dict[str, Any]:
    profile, setups, against = m.telegram_profile, profile_setups(), profile_setups(-1)
    m1 = minutes()
    m5, m15 = resample(m1, M5), resample(m1, M15)
    return {
        "parameters": {name: getattr(profile, name) for name in PROFILE_PARAMETERS},
        "build": {
            "todas": profile.build(setups, m1, m5, m15, 0.01),
            "a la contra": profile.build(against, m1, m5, m15, 0.01),
            "con desfase medido": profile.build(setups, m1, m5, m15, 0.01, 1),
            "sin zonas": profile.build(setups, m1, m5, m15[:50], 0.01),
            "pocas señales": profile.build(setups[:5], m1, m5, m15, 0.01),
            "sin señales": profile.build([], m1, m5, m15, 0.01),
        },
        "indicators": _profile_indicators(m, m1, m5),
        "setups_from_book": _table(
            PROFILE_SETUP, ([s[key] for key in PROFILE_SETUP] for s in profile.setups_from_book(_book_items()))
        ),
        "setups_from_messages": _table(
            PROFILE_SETUP, ([s[key] for key in PROFILE_SETUP] for s in _setups_from_file(m))
        ),
    }


# ---------- Parámetros ----------

# Los que docs/ARCHITECTURE.md (apartado 3) manda eliminar no forman parte de la referencia.
REMOVED_PARAMETERS = {("backtest", "VERDICTS")}
NEW_SETUPS = {"ict", "caja", "apertura935", "rsi_soporte", "ema_pullback", "ema_pivotes"}  # no existen en el original


def parameters(m: Modules) -> dict[str, Any]:
    """Constantes públicas de cada módulo: los parámetros de trading no cambian con la reestructuración."""
    return {
        name: {
            key: _without_new_setups(value)
            for key, value in sorted(vars(getattr(m, name)).items())
            if key.isupper() and not key.startswith("_") and (name, key) not in REMOVED_PARAMETERS
        }
        for name in ("signals", "zones", "levels", "exits", "trade_odds", "backtest")
    }


def _without_new_setups(value: Any) -> Any:
    return {k: v for k, v in value.items() if k not in NEW_SETUPS} if isinstance(value, dict) else value


CASES: dict[str, Callable[[Modules], dict[str, Any]]] = {
    "signals": signals,
    "signals_outcome": signals_outcome,
    "zones": zones,
    "levels": levels,
    "exits": exits,
    "trade_odds": trade_odds,
    "watch": watch,
    "backtest": backtest,
    "broker_time": broker_time,
    "telegram_parser": telegram_parser,
    "telegram_profile": telegram_profile,
    "parameters": parameters,
}


def input_fingerprints() -> dict[str, str]:
    """Huella de las velas de entrada: si cambia, las referencias ya no sirven y hay que regenerarlas."""
    out = {f"{market.name} M5": fingerprint(history(market)) for market in MARKETS}
    return {**out, "XAUUSD M1": fingerprint(minutes())}
