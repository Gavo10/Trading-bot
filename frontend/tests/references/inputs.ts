import type { FibonacciResponse, HistoryItem, HistoryResponse, PublicZone, TradeBarsResponse } from "@/shared/api/contract";
import { backtest, patternsAgent, result, signal, telegramTrade, zonesAgent } from "../builders.ts";

// Entradas inventadas. El generador se las da a la página original y guarda lo que responde; las pruebas se las dan a
// esta y comparan. Al cambiarlas hay que regenerar las referencias.

/** La hora del servidor, que va dos horas por delante de UTC. */
export const NOW = 1_797_357_900;
const UTC_LAG = 2 * 3600;
const HOUR = 3600;
const DAY = 24 * HOUR;

// ---------- Panel: llamadas a sus funciones ----------

interface Call {
  args: readonly unknown[];
  /** Lo que la función lee del estado de la página. */
  state?: object;
}

export const BAR_TIMES = [900, 1800, 2700, 9000, 9900];
export const ZONES = (
  [
    { start: 0, end: null, bottom: 10 },
    { start: 0, end: 1800, bottom: 10 },
    { start: 4500, end: null, bottom: 10 },
    { start: 0, end: null, bottom: 18 },
  ] as const
).map((zone) => ({ kind: "ob", top: 20, ...zone })) as PublicZone[];

const alertOf = { ttl: 30, digits: 5 };
const closed = { closed: 0, gone: 0, pnl: 0, errors: [] };
const lot = (value: number, step: number) => ({ symbol: "XAUUSD", lot: value, step, min: step, max: 50 });
const trait = { key: "zona", name: "Junto a una zona OB/FVG", more: true, telegram: 0.483, random: 0.352 };

export const PANEL_CALLS = {
  clockText: [0, 9, 60, 754, 3600, 14_399].map((seconds) => ({ args: [seconds] })),
  formatLot: [lot(0.1, 0.01), lot(2, 1), lot(0.005, 0.001)].map((config) => ({ args: [config] })),
  barPath: [10, 78, 82, 120].map((tip) => ({ args: [5, 40, 80, tip, 4] })),
  timeToLogical: [0, 900, 1500, 2700, 5000, 9900, 12_000].map((time) => ({ args: [time] })),
  logicalToTime: [-3, 0, 2, 4, 7].map((logical) => ({ args: [logical] })),
  zonesAt: [
    [900, 15],
    [2700, 19],
    [4500, 20],
    [4500, 21],
  ].map((args) => ({ args })),
  signalSource: [
    signal(),
    signal({ setup: "rsi", confirm: "envolvente alcista" }),
    signal({ zone: { tf: "H1", kind: "fvg", start: 1, bottom: 1, top: 2 }, confirm: null }),
  ].map((item) => ({ args: [item] })),
  exitText: ([{}, { XAUUSD: 1 }, { XAUUSD: 2 }, { XAUUSD: 3 }] as Record<string, number>[]).flatMap((closeAtAll) =>
    [signal(), signal({ status: "accepted", close_at: 2 }), signal({ status: "accepted", close_at: 1 })].map((item) => ({
      args: [item],
      state: { closeAtAll },
    })),
  ),
  alertText: [
    { ...signal({ symbol: "EURUSD" }), ...alertOf, kind: "signal" },
    { ...signal({ status: "accepted", agent: "auto" }), ...alertOf, kind: "signal" },
    { ...signal({ status: "accepted", agent: null }), ...alertOf, kind: "signal" },
    { ...telegramTrade(), ...alertOf, symbol: "XAUUSD", kind: "telegram" },
    { ...telegramTrade({ status: "waiting", entry: null }), ...alertOf, symbol: "XAUUSD", kind: "telegram" },
  ].map((alert) => ({ args: [alert] })),
  closeTradesSummary: [
    closed,
    { ...closed, closed: 1, pnl: 2.5 },
    { ...closed, closed: 3, pnl: -4, gone: 1 },
    { ...closed, gone: 2, errors: [{ tickets: [1, 2], message: "mercado cerrado" }] },
  ].flatMap((body) => ["all", "loss"].map((which) => ({ args: [body, which, "XAUUSD"] }))),
  mcSummary: [result(), result({ trades: 0 }), null].map((row) => ({ args: [row] })),
  mcLine: [result(), result({ trades: 0, days: 1 }), result({ tp1: null, total: -3 })].map((row) => ({ args: ["Fila", row] })),
  mcLines: ["no_perdedora", "rentable", null].flatMap((gate) =>
    ["patterns", "telegram", "zones", "auto"].map((agent) => ({ args: [agent], state: { backtest: { ...backtest, gate } } })),
  ),
  autoRuleText: ["no_perdedora", "rentable", null].flatMap((gate) =>
    [
      { min_probability: null, min_samples: 0 },
      { min_probability: 0.5, min_samples: 0 },
      { min_probability: 0.55, min_samples: 30 },
    ].map((rule) => ({ args: [{ gate, ...rule }] })),
  ),
  telegramProfileLines: [
    { args: [{ signals: 121, matched: 120, traits: [], style: [trait], tp1_rate: 0.624, tp1_known: 117, random_tp1_rate: 0.655 }] },
  ],
} satisfies Record<string, readonly Call[]>;

/** Lo que leen todas si su llamada no dice otra cosa. */
export const PANEL_STATE = { timeframe: "M15", backtest, patternsAgent, zonesAgent, closeAtAll: {}, chartZones: { zones: ZONES } };

// ---------- Historial ----------

const trade = (position: number, changes: Partial<HistoryItem>): HistoryItem => {
  const { open_time = NOW - 5 * HOUR, close_time = NOW - 4 * HOUR } = changes;
  return {
    position,
    symbol: "XAUUSD",
    side: "buy",
    volume: 0.01,
    open_time,
    entry: 2300,
    sl: 2290,
    tp: 2320,
    sl_open: 2290,
    tp_open: 2320,
    sl_tp_from: "close",
    close_time,
    exit: 2310,
    profit: 10,
    opened_by: "app",
    closed_by: "app",
    magic: 1,
    comment: "",
    open: false,
    strategy: null,
    strategy_name: null,
    timeframe: null,
    prob_open: null,
    prob_basis: null,
    prob_live: null,
    prob_target: null,
    open_utc: open_time - UTC_LAG,
    close_utc: close_time === null ? null : close_time - UTC_LAG,
    ...changes,
  };
};
const pullback = { strategy: "pullback", strategy_name: "Pullback", timeframe: "M15", detail: "Pullback M15" };
const stillOpen = { open: true, close_time: null, close_utc: null, exit: null, closed_by: null, sl_tp_from: "now" } as const;

const ROWS: HistoryItem[] = [
  trade(101, { ...pullback, ...stillOpen, open_time: NOW - 40 * 60, profit: 1.25, prob_open: 0.645, prob_basis: "estrategia", prob_live: 0.71, prob_target: 1, tps: [2310, 2320, 2350], tp: 2350, tp_open: 2350 }),
  trade(102, { ...pullback, opened_by: "auto", closed_by: "sl", sl: 2300, tps: [2310, 2320, 2350], tp_open: 2320, exit: 2300, profit: 0, prob_open: 0.58, prob_basis: "estrategia" }),
  trade(103, { strategy: "rsi", strategy_name: "RSI", timeframe: "H1", detail: "RSI H1", side: "sell", sl: 2312.5, sl_open: 2310, tp: 2285, tp_open: 2280, exit: 2312.5, profit: -12.5, closed_by: "sl", prob_open: 0.52, prob_basis: "estrategia", open_time: NOW - 3 * DAY, close_time: NOW - 2 * DAY }),
  trade(104, { symbol: "EURUSD", opened_by: "telegram", closed_by: "telegram", strategy: "pulse", strategy_name: "FX KINGS - PULSE", detail: "FX KINGS - PULSE", entry: 1.08512, sl: 1.083, sl_open: 1.083, tp: 1.09, tp_open: 1.09, exit: 1.08744, profit: 23.2, prob_open: 0.637, prob_basis: "telegram" }),
  trade(105, { symbol: "EURUSD", opened_by: "telegram", closed_by: "sl", strategy: "londres", strategy_name: "FX KINGS - LONDRES", detail: "FX KINGS - LONDRES", entry: 1.0851, sl: 1.083, sl_open: 1.083, tp: 0, tp_open: 0, exit: 1.083, profit: -21, open_time: NOW - 12 * DAY, close_time: NOW - 10 * DAY }),
  trade(106, { opened_by: "zones", closed_by: "tp", strategy: "ob", strategy_name: "Order Block", timeframe: "H1>M15", detail: "Order Block H1 → M15", exit: 2320, profit: 20, prob_open: 0.91, prob_basis: "estrategia" }),
  trade(107, { opened_by: "auto", closed_by: "stopout", strategy: "fvg", strategy_name: "FVG", timeframe: "H4>M30", detail: "FVG H4 → M30", side: "sell", sl: 2310, sl_open: 2310, tp: 2280, tp_open: 2280, exit: 2310, profit: -10, prob_open: 0.49, prob_basis: "estrategia", open_time: NOW - 8 * DAY, close_time: NOW - 7 * DAY + 60 }),
  trade(108, { opened_by: "mobile", closed_by: "desktop", sl: 0, sl_open: 0, tp: 0, tp_open: 0, magic: 0, profit: 3.4, open_time: NOW - 400 * DAY, close_time: NOW - 400 * DAY + 50 * 60 }),
  trade(109, { symbol: "US30", opened_by: "program", closed_by: "program", magic: 77, comment: "otro bot", entry: 39_120.123456, sl: 39_000, sl_open: 39_000, tp: 39_300, tp_open: 39_300, exit: 39_140, sl_tp_from: "open", profit: 2, prob_open: 0.4, prob_basis: "distancias", open_utc: null, close_utc: null }),
  trade(110, { opened_by: "web", closed_by: null, exit: 0, profit: -0.004 }),
  trade(111, { ...pullback, ...stillOpen, symbol: "EURUSD", side: "sell", entry: 1.08, sl: 1.082, sl_open: 1.082, tp: 1.076, tp_open: 1.076, profit: -0.8, prob_open: 0.55, prob_basis: "distancias", prob_live: 0.4, prob_target: null }),
  trade(112, { ...pullback, opened_by: "app", closed_by: "app", exit: 2310, profit: 10, prob_open: 0.66, prob_basis: "estrategia", open_time: NOW - 30 * HOUR, close_time: NOW - 26 * HOUR }),
];

export const HISTORY: HistoryResponse = {
  rows: ROWS,
  currency: "USD",
  digits: { XAUUSD: 2, EURUSD: 5 },
  symbols: { XAUUSD: "XAUUSD+", EURUSD: "EURUSD+", US30: "US30" },
  now: NOW,
};

const everything = { period: "all", opened: "", closed: "", symbol: "", clock: "server" };
export const HISTORY_FILTERS = [
  {},
  { clock: "local" },
  { period: "day" },
  { period: "week", clock: "local" },
  { opened: "patterns" },
  { opened: "zones" },
  { opened: "auto" },
  { opened: "telegram", symbol: "EURUSD" },
  { closed: "open" },
  { closed: "sl", period: "week" },
  { symbol: "US30" },
  { opened: "mobile", period: "day" },
  { opened: "ya no está", closed: "tampoco" },
].map((filters) => ({ ...everything, ...filters }));

const bars = (from: number, step: number, closes: readonly number[]) =>
  closes.map((close, index) => ({ time: from + index * step, open: close - 1, high: close + 2, low: close - 2, close }));

const tradeBars = (changes: Partial<TradeBarsResponse>): TradeBarsResponse => ({
  symbol: "XAUUSD",
  timeframe: "M15",
  requested: null,
  wanted: "M15",
  bars: bars(NOW - 5 * HOUR, 900, [2300, 2304, 2309]),
  partial: false,
  now: NOW,
  ...changes,
});

/** Operaciones elegidas en el historial y las velas con las que responde el servidor. */
export const TRADE_VIEWS = [
  { position: 101, clock: "server", response: tradeBars({ bars: bars(NOW - HOUR, 900, [2299, 2301, 2303]) }) },
  { position: 102, clock: "local", response: tradeBars({}) },
  { position: 103, clock: "server", response: tradeBars({ requested: "H1", timeframe: "H1", wanted: "H1" }) },
  { position: 105, clock: "server", response: tradeBars({ symbol: "EURUSD", timeframe: "H4", wanted: "M30" }) },
  { position: 107, clock: "local", response: tradeBars({ partial: true }) },
  { position: 108, clock: "local", response: tradeBars({ timeframe: null, bars: [] }) },
  { position: 109, clock: "local", response: tradeBars({ symbol: "US30" }) },
  { position: 110, clock: "server", response: tradeBars({}) },
] as const;

// ---------- Análisis ----------

const noFilters = { period: "all", strategy: "", tf: "", prob: "", symbol: "" };
export const ANALYSIS_CHOICES = [
  { agent: "patterns" },
  { agent: "patterns", clock: "local" },
  { agent: "patterns", strategy: "pullback", tf: "M15" },
  { agent: "patterns", period: "week", prob: "min60" },
  { agent: "patterns", prob: "r50" },
  { agent: "patterns", prob: "none" },
  { agent: "patterns", strategy: "breakout", tf: "H4", prob: "otra" },
  { agent: "zones" },
  { agent: "zones", period: "day", strategy: "ob" },
  { agent: "telegram" },
  { agent: "telegram", prob: "none", period: "week" },
].map((choice) => ({ clock: "server", ...noFilters, ...choice }));

const RETRACEMENTS = [0.236, 0.382, 0.5, 0.618, 0.786];
const EXTENSIONS = [1.272, 1.618];
const LEVELS = [
  ...[0, 1].map((ratio) => ({ kind: "edge", ratio }) as const),
  ...RETRACEMENTS.map((ratio) => ({ kind: "retracement", ratio }) as const),
  ...EXTENSIONS.map((ratio) => ({ kind: "extension", ratio }) as const),
];
/** De A a B; la extensión se mide desde A. */
const impulse = (a: number, b: number, changes: object) => ({
  dir: b > a ? 1 : -1,
  a: { time: NOW - 2 * DAY, price: a },
  b: { time: NOW - DAY, price: b },
  b_confirmed: true,
  atr: 4.2,
  levels: LEVELS.map(({ kind, ratio }) => ({ kind, ratio, price: kind === "extension" ? a + ratio * (b - a) : b - ratio * (b - a) })),
  now: 0.3,
  ...changes,
});
const study = (averages: readonly (number | null)[]): FibonacciResponse["study"] => ({
  tf: "M15",
  bars: 20_000,
  from: NOW - 300 * DAY,
  to: NOW,
  impulses: 1234,
  rows: [0.382, 0.45, 0.618].map((ratio, index) => ({
    ratio,
    fib: ratio !== 0.45,
    trades: [812, 1045, 12][index] ?? 0,
    targets: [0, ...EXTENSIONS].map((target, position) => {
      const average = averages[(index + position) % averages.length] ?? null;
      return { ratio: target, hit: average === null ? null : 0.41, avg_r: average, break_even: 0.38 };
    }),
  })),
});
const fibonacci = (fib: object | null, changes: Partial<FibonacciResponse> = {}): FibonacciResponse => ({
  symbol: "XAUUSD",
  name: "XAUUSD+",
  digits: 2,
  timeframe: "M15",
  fib: fib as FibonacciResponse["fib"],
  bars: bars(NOW - 3 * HOUR, 900, [2300, 2310]),
  params: {
    pivot: 3,
    sr_bars: 300,
    sr_tolerance: 0.5,
    sr_min_touches: 2,
    sr_per_side: 3,
    zigzag_atr: 5,
    retracements: RETRACEMENTS,
    extensions: EXTENSIONS,
    study_levels: [0.382, 0.618],
    control_levels: [0.45],
    targets: [0, ...EXTENSIONS],
    max_bars: { M15: 1000 },
  },
  study: study([0.12, -0.05, null]),
  study_at: NOW,
  ...changes,
});
export const FIBONACCI_RESPONSES = [
  fibonacci(impulse(2300, 2340, {})),
  fibonacci(impulse(2340, 2300, { now: 0.65, b_confirmed: false }), { study: study([-0.2, -0.01]) }),
  fibonacci(impulse(2300, 2340, { now: 0.9, atr: null }), { study: null }),
  fibonacci(impulse(2300, 2340, { now: -0.31 }), { study: study([null]) }),
  fibonacci(impulse(2300, 2340, { now: 1.2 })),
  fibonacci(null, { bars: [] }),
];

/** La gráfica del resultado acumulado, en píxeles. */
export const CHART_SIZE = { width: 820, height: 260 };
