"""Las cinco estrategias de los videos de El Sensei y Alex Ruiz que pasaron el estudio de
`docs/estudios/ESTRATEGIAS-YOUTUBE.md`. Cada una es un agente con su casilla y solo opera los símbolos en los que pasó:

- caja (La Caja de las 9:30), apertura935 (Scalping de las 9:35), rsi_soporte (RSI con soporte) y ema_pullback (EMA 50
  y pullback), en el oro;
- ema_pivotes (EMA 50 y pivotes), en BTCUSD.

Todas entran a mercado al cierre de la vela de la señal, con un solo TP, sin parciales ni trailing. Las dos de la
apertura de Nueva York cierran a las 16:00 de Nueva York lo que siga abierto. Las horas son las de Nueva York.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.domain import ict
from app.domain.indicators import ema, rsi
from app.domain.models import DAY_SECONDS, TIMEFRAME_SECONDS, AgentName, Bar, Setup, SetupKind, Side, direction

OPEN_MINUTE = 570  # 9:30
BOX_END = 585  # 9:45: cierra la vela de M15 de las 9:30
SESSION_END = 720  # 12:00: ya no se buscan entradas
CLOSE_MINUTE = 960  # 16:00: se cierra lo que siga abierto
HORIZON_DAYS = 10  # en el backtest, lo que siga abierto tras estos días se valora al cierre


class Columns:
    """Las velas en columnas, con el spread en precio y el minuto y el día de Nueva York de cada una."""

    def __init__(self, bars: Sequence[Bar], point: float, offset: int | None = None) -> None:
        self.time = [b.time for b in bars]
        self.open = [b.open for b in bars]
        self.high = [b.high for b in bars]
        self.low = [b.low for b in bars]
        self.close = [b.close for b in bars]
        self.spread = [b.spread * point for b in bars]
        self.ny = ict.new_york(self.time, offset)
        self.minute = [t // 60 % 1440 for t in self.ny]
        self.day = [t // DAY_SECONDS for t in self.ny]

    def __len__(self) -> int:
        return len(self.close)

    def ask(self, i: int) -> float:
        return self.close[i] + self.spread[i]

    def sessions(self, start: int, end: int) -> dict[int, list[int]]:
        """Por día, las velas que empiezan entre los minutos `start` y `end`."""
        days: dict[int, list[int]] = {}
        for i, minute in enumerate(self.minute):
            if start <= minute < end:
                days.setdefault(self.day[i], []).append(i)
        return days


Found = dict[int, Setup]


@dataclass(frozen=True, slots=True)
class Strategy:
    """`window`: minutos de Nueva York en los que entra, si no es a cualquier hora (para el azar del backtest);
    `close_minute`: minuto de Nueva York en el que cierra lo que siga abierto."""

    setup: SetupKind
    agent: AgentName
    name: str
    video: str
    timeframe: str
    symbols: tuple[str, ...]  # cómo empieza el nombre de los símbolos que opera
    find: Callable[[Columns], Found]
    window: tuple[int, int] | None = None
    close_minute: int | None = None

    def applies(self, symbol: str) -> bool:
        return symbol.upper().startswith(self.symbols)


def _levels(setup: SetupKind, side: Side, entry: float, sl: float, tp: float) -> Setup | None:
    sign = direction(side)
    if sign * (entry - sl) <= 0 or sign * (tp - entry) <= 0:
        return None
    return Setup(setup, side, entry, sl, (tp,))


def _at_r(setup: SetupKind, side: Side, entry: float, sl: float, target_r: float) -> Setup | None:
    return _levels(setup, side, entry, sl, entry + target_r * (entry - sl))


def _engulfs(c: Columns, i: int, long: bool) -> bool:
    """La vela `i` va en esa dirección, envuelve el cuerpo de la anterior (contraria) y es más grande."""
    p = i - 1
    bigger = c.high[i] - c.low[i] > c.high[p] - c.low[p]
    if long:
        turn = c.close[i] > c.open[i] and c.close[p] < c.open[p]
        return turn and c.close[i] >= c.open[p] and c.open[i] <= c.close[p] and bigger
    turn = c.close[i] < c.open[i] and c.close[p] > c.open[p]
    return turn and c.close[i] <= c.open[p] and c.open[i] >= c.close[p] and bigger


def _box(c: Columns) -> Found:
    """La Caja de las 9:30: la vela de M15 de las 9:30, un cierre fuera, que vuelva a tocarla y una envolvente."""
    found: Found = {}
    for idx in c.sessions(OPEN_MINUTE, SESSION_END).values():
        box = [i for i in idx if c.minute[i] < BOX_END]
        rest = [i for i in idx if c.minute[i] >= BOX_END]
        if not box or c.minute[box[0]] != OPEN_MINUTE or not rest:
            continue
        high, low = max(c.high[i] for i in box), min(c.low[i] for i in box)
        middle, size = (high + low) / 2, high - low
        side: Side | None = None
        touched = False
        for i in rest:
            if side is None:
                side = "long" if c.close[i] > high else "short" if c.close[i] < low else None
                continue
            long = side == "long"
            if not touched:
                touched = c.low[i] <= high if long else c.high[i] >= low
                continue
            if _engulfs(c, i, long):
                entry = c.ask(i) if long else c.close[i]
                sl = middle if long else middle + c.spread[i]
                if setup := _levels("caja", side, entry, sl, entry + direction(side) * size):
                    found[i] = setup
                break
            if c.close[i] < low if long else c.close[i] > high:
                break  # se fue al otro lado
    return found


def _opening_range(c: Columns) -> Found:
    """Scalping de las 9:35: la vela de M5 de las 9:30, un cierre fuera y un retesteo que cierra fuera."""
    found: Found = {}
    for idx in c.sessions(OPEN_MINUTE, SESSION_END).values():
        if c.minute[idx[0]] != OPEN_MINUTE:
            continue
        high, low = c.high[idx[0]], c.low[idx[0]]
        middle = (high + low) / 2
        side: Side | None = None
        for i in idx[1:]:
            if side is None:
                side = "long" if c.close[i] > high else "short" if c.close[i] < low else None
                continue
            long = side == "long"
            if c.close[i] < middle if long else c.close[i] > middle:
                break
            if c.low[i] <= high < c.close[i] if long else c.high[i] >= low > c.close[i]:
                entry = c.ask(i) if long else c.close[i]
                if setup := _at_r("apertura935", side, entry, middle if long else middle + c.spread[i], 2.0):
                    found[i] = setup
                break
    return found


def _swings(values: Sequence[float], top: bool, width: int = 2) -> list[bool]:
    """Si cada vela es un máximo (o mínimo) con `width` velas más bajas (o más altas) a cada lado."""
    marks = [False] * len(values)
    for j in range(width, len(values) - width):
        around = [*values[j - width : j], *values[j + 1 : j + 1 + width]]
        marks[j] = all(values[j] > v for v in around) if top else all(values[j] < v for v in around)
    return marks


def _rsi_support(c: Columns) -> Found:
    """RSI con soporte: RSI(14) bajo 30 sobre un soporte y vela de giro (en ventas, sobre 70 en una resistencia)."""
    found: Found = {}
    values = rsi(c.close, 14)
    lows, highs = _swings(c.low, top=False), _swings(c.high, top=True)
    for i in range(30, len(c)):
        p = i - 1
        before, now = values[p], values[i]
        if before is None:
            continue
        tolerance = (max(c.high[i - 14 : i]) - min(c.low[i - 14 : i])) * 0.15
        recent = range(max(2, i - 150), i - 5)
        if min(before, 100 if now is None else now) < 30 and c.close[i] > c.open[i] and c.close[i] > c.high[p]:
            low = min(c.low[p], c.low[i])
            near = any(lows[j] and abs(low - c.low[j]) <= tolerance for j in recent)
            if near and (setup := _at_r("rsi_soporte", "long", c.ask(i), min(c.low[i - 3 : i + 1]), 2.0)):
                found[i] = setup
        if max(before, 0 if now is None else now) > 70 and c.close[i] < c.open[i] and c.close[i] < c.low[p]:
            high = max(c.high[p], c.high[i])
            if any(highs[j] and abs(high - c.high[j]) <= tolerance for j in recent):
                sl = max(c.high[i - 3 : i + 1]) + c.spread[i]
                if setup := _at_r("rsi_soporte", "short", c.close[i], sl, 2.0):
                    found[i] = setup
    return found


def _hourly_closes(c: Columns) -> tuple[list[float], list[int]]:
    """Cierres de H1 armados con las velas, y la vela de H1 en la que está cada una."""
    closes: list[float] = []
    hour_of: list[int] = []
    current = None
    for time, close in zip(c.time, c.close, strict=True):
        if time // 3600 != current:
            current = time // 3600
            closes.append(close)
        else:
            closes[-1] = close
        hour_of.append(len(closes) - 1)
    return closes, hour_of


def _ema_pullback(c: Columns) -> Found:
    """EMA 50 y pullback: la tendencia por la EMA 50 de H1 y la entrada al tocar la EMA 50 de M5, como mucho una cada
    hora."""
    found: Found = {}
    fast = ema(c.close, 50)
    hourly, hour_of = _hourly_closes(c)
    slow = ema(hourly, 50)
    last = -999
    for i in range(60, len(c)):
        j = hour_of[i] - 1  # la última de H1 cerrada
        if j < 50 or i - last < 12:
            continue
        up, p = hourly[j] > slow[j], i - 1
        setup = None
        if up and c.close[p] > fast[p] and c.low[i] <= fast[i] < c.close[i] and c.close[i] > c.open[i]:
            setup = _at_r("ema_pullback", "long", c.ask(i), min(c.low[i - 5 : i + 1]), 2.0)
        elif not up and c.close[p] < fast[p] and c.high[i] >= fast[i] > c.close[i] and c.close[i] < c.open[i]:
            sl = max(c.high[i - 5 : i + 1]) + c.spread[i]
            setup = _at_r("ema_pullback", "short", c.close[i], sl, 2.0)
        if setup:
            found[i], last = setup, i
    return found


def _ema_pivots(c: Columns) -> Found:
    """EMA 50 y pivotes: cruce de la EMA 50 en H1 sin un pivote del día anterior entre la entrada y 1R; TP a 1,5R."""
    found: Found = {}
    line = ema(c.close, 50)
    daily: dict[int, tuple[float, float, float]] = {}
    for i, day in enumerate(c.day):
        high, low, _ = daily.get(day, (c.high[i], c.low[i], 0.0))
        daily[day] = (max(high, c.high[i]), min(low, c.low[i]), c.close[i])
    for i in range(60, len(c)):
        p = i - 1
        previous = daily.get(c.day[i] - 1) or daily.get(c.day[i] - 3)
        if previous is None:
            continue
        high, low, close = previous
        pivot = (high + low + close) / 3
        levels = (pivot, 2 * pivot - low, 2 * pivot - high)
        if c.close[p] <= line[p] and c.close[i] > line[i]:
            entry, sl = c.ask(i), min(c.low[i - 10 : i + 1])
            clear = not any(entry < level < 2 * entry - sl for level in levels)
            if clear and (setup := _at_r("ema_pivotes", "long", entry, sl, 1.5)):
                found[i] = setup
        elif c.close[p] >= line[p] and c.close[i] < line[i]:
            entry, sl = c.close[i], max(c.high[i - 10 : i + 1]) + c.spread[i]
            clear = not any(2 * entry - sl < level < entry for level in levels)
            if clear and (setup := _at_r("ema_pivotes", "short", entry, sl, 1.5)):
                found[i] = setup
    return found


_SENSEI, _ALEX = "El Sensei", "Alex Ruiz"
STRATEGIES: tuple[Strategy, ...] = (
    Strategy(
        "caja",
        "caja",
        "La Caja de las 9:30",
        f"https://www.youtube.com/watch?v=4lNfirxd3DU ({_SENSEI})",
        "M5",
        ("XAU",),
        _box,
        (BOX_END, SESSION_END),
        CLOSE_MINUTE,
    ),
    Strategy(
        "apertura935",
        "apertura935",
        "Scalping de las 9:35",
        f"https://www.youtube.com/watch?v=i3083I8HkwU ({_SENSEI})",
        "M5",
        ("XAU",),
        _opening_range,
        (OPEN_MINUTE + 5, SESSION_END),
        CLOSE_MINUTE,
    ),
    Strategy(
        "rsi_soporte",
        "rsi_soporte",
        "RSI con soporte",
        f"https://www.youtube.com/watch?v=-qdavWtU1kU ({_ALEX})",
        "H1",
        ("XAU",),
        _rsi_support,
    ),
    Strategy(
        "ema_pullback",
        "ema_pullback",
        "EMA 50 y pullback",
        f"https://www.youtube.com/watch?v=WFBKE_3uszU ({_ALEX})",
        "M5",
        ("XAU",),
        _ema_pullback,
    ),
    Strategy(
        "ema_pivotes",
        "ema_pivotes",
        "EMA 50 y pivotes",
        f"https://www.youtube.com/watch?v=_VOopnj2HlE ({_ALEX})",
        "H1",
        ("BTC",),
        _ema_pivots,
    ),
)
BY_SETUP: dict[str, Strategy] = {s.setup: s for s in STRATEGIES}
SETUPS: tuple[str, ...] = tuple(BY_SETUP)
TIMEFRAMES: tuple[str, ...] = tuple(dict.fromkeys(s.timeframe for s in STRATEGIES))


def for_symbol(symbol: str, timeframe: str | None = None) -> list[Strategy]:
    return [s for s in STRATEGIES if s.applies(symbol) and timeframe in (None, s.timeframe)]


def entries(
    bars: Sequence[Bar], timeframe: str, symbol: str, point: float, offset: int | None = None
) -> dict[int, list[Setup]]:
    """Las entradas de las estrategias de `symbol` en `timeframe` con las velas cerradas `bars`, por el índice de la
    vela en la que se entra."""
    strategies = for_symbol(symbol, timeframe)
    if not strategies or len(bars) < 2:
        return {}
    columns = Columns(bars, point, offset)
    found: dict[int, list[Setup]] = {}
    for strategy in strategies:
        for i, setup in strategy.find(columns).items():
            found.setdefault(i, []).append(setup)
    return found


def deadline(setup: str, bar_time: int, offset: int | None = None) -> int | None:
    """Hora del servidor en la que se cierra lo que siga abierto de una señal de `setup` de la vela `bar_time`, o None
    si no tiene hora de cierre."""
    strategy = BY_SETUP.get(setup)
    if strategy is None or strategy.close_minute is None:
        return None
    ny = ict.new_york([bar_time], offset)[0]
    return bar_time + (ny // DAY_SECONDS * DAY_SECONDS + strategy.close_minute * 60 - ny)


def horizon(strategy: Strategy, times: Sequence[int], i: int, offset: int | None = None) -> int:
    """Velas que sigue abierto en el backtest un trade que entra al cierre de la vela `i`: hasta la hora de cierre de
    la estrategia, o HORIZON_DAYS días."""
    longest = HORIZON_DAYS * DAY_SECONDS // TIMEFRAME_SECONDS[strategy.timeframe]
    end = deadline(strategy.setup, times[i], offset)
    if end is None or times[-1] <= end:
        return longest
    count = 0
    while i + 1 + count < len(times) and times[i + 1 + count] <= end:
        count += 1
    return max(count, 1)
