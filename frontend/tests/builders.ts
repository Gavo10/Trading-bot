import type {
  Account,
  AutoAgent,
  BacktestView,
  HistoryMessage,
  PatternsAgent,
  PositionItem,
  SignalItem,
  StrategyResult,
  TelegramItem,
  TelegramView,
  UpdateMessage,
  ZonesAgent,
} from "@/shared/api/contract";
import { type LiveState, applyMessage, initialState, socketOpened } from "@/shared/live/state";

// Datos inventados con la forma de los del servidor.

export const signal = (changes: Partial<SignalItem> = {}): SignalItem => ({
  id: "XAUUSD-1",
  timeframe: "M15",
  setup: "pullback",
  setup_name: "Pullback en tendencia",
  side: "long",
  bar_time: 1_797_355_800,
  entry: 2278.97,
  sl: 2272.57,
  tp: 2310.97,
  probability: 0.464,
  samples: 110,
  status: "pending",
  outcome: null,
  outcome_time: null,
  lot: 0.01,
  pnl: null,
  ticket: null,
  open_time: null,
  live_pnl: null,
  zone: null,
  agent: null,
  note: null,
  symbol: "XAUUSD",
  tp1: 2285.37,
  stage: 0,
  tps: [2285.37, 2291.77, 2310.97],
  close_at: null,
  prob_open: null,
  prob_live: null,
  prob_target: null,
  confirm: "martillo",
  in_doubt: false,
  ...changes,
});

export const openSignal = (changes: Partial<SignalItem> = {}): SignalItem =>
  signal({
    status: "accepted",
    ticket: 501,
    open_time: 1_797_357_600,
    live_pnl: 0.25,
    prob_open: 0.645,
    prob_live: 0.663,
    prob_target: 1,
    ...changes,
  });

export const position = (changes: Partial<PositionItem> = {}): PositionItem => ({
  ticket: 601,
  side: "short",
  volume: 0.02,
  entry: 2279.24,
  sl: 2291.24,
  tp: 2259.24,
  profit: -0.4,
  time: 1_797_357_790,
  origin: "mobile",
  prob_live: 0.381,
  ...changes,
});

export const telegramTrade = (changes: Partial<TelegramItem> = {}): TelegramItem => ({
  id: "100:3",
  channel: "FX KINGS - PULSE",
  posted: 1_797_350_691,
  status: "open",
  side: "short",
  zone: [2278.93, 2281.93],
  sl: 2286.93,
  tps: [2274.93, 2270.93, 2266.93],
  setup_no: null,
  reason: null,
  ticket: 701,
  entry: 2278.92,
  lot: 0.01,
  open_time: 1_797_357_891,
  stage: 0,
  cur_sl: 2286.93,
  cur_tp: 2266.93,
  live_pnl: -0.33,
  note: null,
  fixes: null,
  close_at: null,
  prob_open: 0.637,
  prob_live: 0.608,
  prob_target: 1,
  ...changes,
});

const exit = { sl_atr: 2, tp_atr: [2, 4, 10], tp_count: 3, trail_atr: 3, trail_from: 1 };

export const patternsAgent: PatternsAgent = {
  enabled: true,
  timeframes: ["M15", "M30", "H1"],
  rsi_on: true,
  max_spread_atr: 0.1,
  exit,
  setups: { pullback: "Pullback en tendencia", rsi: "Reversión RSI", breakout: "Ruptura de rango" },
};

export const zonesAgent: ZonesAgent = {
  enabled: false,
  ready: true,
  days: 10,
  timeframes: ["H1", "H4"],
  entry_timeframes: ["M15", "M30"],
  gate: "no_perdedora",
  max_spread_atr: 0.1,
  exit,
  count: 75,
  counts: { XAUUSD: 29, EURUSD: 22, BTCUSD: 24 },
  min_checks: 2,
};

export const autoAgent: AutoAgent = { enabled: false, min_probability: null, min_samples: 0, gate: "no_perdedora" };

export const telegramView = (items: TelegramItem[] = []): TelegramView => ({
  agent: { status: "connected", message: "Conectado", channels: ["FX KINGS - LONDRES", "FX KINGS - PULSE"], enabled: true },
  profile: null,
  items,
});

export const result = (changes: Partial<StrategyResult> = {}): StrategyResult => ({
  trades: 61,
  total: 349.09,
  halves: [222.12, -126.97],
  p_profit: 0.998,
  p_random: 0.227,
  avg: 5.72,
  win: 0.459,
  p5: 143.79,
  p50: 342.92,
  p95: 571.69,
  dd95: 73.44,
  verdict: "sin confirmar",
  setup: "pullback",
  tf: "M15",
  name: "Pullback",
  days: 89,
  tp1: 0.574,
  ...changes,
});

export const backtest: BacktestView = {
  ready: true,
  gate: "no_perdedora",
  require_telegram: false,
  min_trades: 30,
  confidence: 0.95,
  bootstrap: 2000,
  random_runs: 2000,
  symbols: {
    XAUUSD: [result(), result({ setup: "ob", name: "Order Block", verdict: "rentable", halves: [1, 2] })],
    EURUSD: [result({ verdict: "no rentable", total: -12.5, p_profit: 0.2 }), result({ setup: "rsi", trades: 0, tf: "M30" })],
  },
  telegram: [result({ setup: "telegram", name: "FX KINGS - PULSE", tf: "" })],
};

export const account = (changes: Partial<Account> = {}): Account => ({
  balance: 10_391.18,
  equity: 10_390.17,
  currency: "USD",
  demo: true,
  ...changes,
});

export const history = (changes: Partial<HistoryMessage> = {}): HistoryMessage => ({
  type: "history",
  version: 60,
  mode: "simulado",
  symbol: "XAUUSD+",
  symbol_key: "XAUUSD",
  main_symbol: "XAUUSD",
  symbols: ["XAUUSD", "EURUSD", "BTCUSD"].map((key) => ({ key, name: `${key}+` })),
  digits: 2,
  lot: { symbol: "XAUUSD", lot: 0.01, min: 0.01, max: 50, step: 0.01 },
  timeframe: "M15",
  bars: [{ time: 1_797_355_800, open: 2280, high: 2281, low: 2278, close: 2279 }],
  utc_offset: 2,
  ...changes,
});

export const update = (changes: Omit<Partial<UpdateMessage>, "type"> = {}): UpdateMessage => ({
  type: "update",
  ...changes,
});

const agents = {
  patterns_agent: patternsAgent,
  zones_agent: zonesAgent,
  auto_agent: autoAgent,
  telegram: telegramView(),
  backtest,
  close_at_all: {},
  account: account(),
};

/** El estado con `history` y un primer `update`, como recién abierta la página. */
export function loadedState(
  changes: Omit<Partial<UpdateMessage>, "type"> = {},
  { now = 1000, ...instrument }: Partial<HistoryMessage> & { now?: number } = {},
): LiveState {
  const opened = socketOpened(initialState("XAUUSD", "M15"));
  return applyMessage(applyMessage(opened, history(instrument), now), update({ ...agents, ...changes }), now);
}
