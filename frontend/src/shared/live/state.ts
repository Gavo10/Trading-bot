import type {
  Account,
  AutoAgent,
  BacktestView,
  Candle,
  Contract,
  DailyResponse,
  HistoryMessage,
  IctAgent,
  StrategyAgent,
  LevelsView,
  LotResponse,
  PatternsAgent,
  PositionItem,
  SignalItem,
  TelegramView,
  UpdateMessage,
  WatchView,
  ZonesAgent,
  ZonesView,
} from "../api/contract";
import type { Timeframe } from "../trading/timeframes";

export type LiveMessage = Contract["message"];

/** Lo que dice `history` del símbolo cargado. */
export type Instrument = Pick<
  HistoryMessage,
  "version" | "symbol" | "symbol_key" | "main_symbol" | "symbols" | "digits" | "utc_offset"
>;

/** Lo que depende del símbolo: se olvida al cambiar a otro. */
interface SymbolData {
  lot: LotResponse | null;
  signals: readonly SignalItem[];
  positions: readonly PositionItem[];
  zones: ZonesView | null;
  watch: WatchView | null;
  levels: LevelsView | null;
}

interface CommonData {
  account: Account | null;
  daily: DailyResponse | null;
  telegram: TelegramView | null;
  patternsAgent: PatternsAgent | null;
  autoAgent: AutoAgent | null;
  zonesAgent: ZonesAgent | null;
  ictAgent: IctAgent | null;
  strategyAgents: readonly StrategyAgent[] | null;
  backtest: BacktestView | null;
  closeAtAll: Readonly<Record<string, number>> | null;
}

/**
 * Todo lo que llega del servidor, salvo las velas, que van directas a la gráfica. `isStale`: se cortó la conexión y lo
 * que hay es de antes; `symbolKey`: el elegido, que puede no haberse cargado todavía.
 */
export interface LiveState extends SymbolData, CommonData {
  socket: "connecting" | "open" | "closed";
  isTerminalLost: boolean;
  isBrokerConnected: boolean;
  isStale: boolean;
  historyAt: number | null;
  lastMoveAt: number | null;
  lastMessageAt: number | null;
  timeframe: Timeframe;
  symbolKey: string | null;
  instrument: Instrument | null;
  lastBar: Candle | null;
}

const EMPTY_SYMBOL: SymbolData = { lot: null, signals: [], positions: [], zones: null, watch: null, levels: null };
const EMPTY_COMMON: CommonData = {
  account: null,
  daily: null,
  telegram: null,
  patternsAgent: null,
  autoAgent: null,
  zonesAgent: null,
  ictAgent: null,
  strategyAgents: null,
  backtest: null,
  closeAtAll: null,
};

export const initialState = (symbolKey: string | null, timeframe: Timeframe): LiveState => ({
  ...EMPTY_SYMBOL,
  ...EMPTY_COMMON,
  socket: "connecting",
  isTerminalLost: false,
  isBrokerConnected: true,
  isStale: false,
  historyAt: null,
  lastMoveAt: null,
  lastMessageAt: null,
  timeframe,
  symbolKey,
  instrument: null,
  lastBar: null,
});

export function selectChart(
  state: LiveState,
  { symbol = state.symbolKey, timeframe = state.timeframe }: { symbol?: string | null; timeframe?: Timeframe },
): LiveState {
  const changed = { ...state, symbolKey: symbol, timeframe, zones: null };
  return symbol === state.symbolKey ? changed : { ...changed, ...EMPTY_SYMBOL };
}

export const socketOpened = (state: LiveState): LiveState => ({ ...state, socket: "open" });
export const socketClosed = (state: LiveState): LiveState => ({
  ...state,
  socket: "closed",
  isStale: state.historyAt !== null,
});

/** El estado después de un mensaje de `/ws`. `now` en milisegundos. */
export function applyMessage(state: LiveState, message: LiveMessage, now: number): LiveState {
  switch (message.type) {
    case "history":
      return applyHistory(state, message, now);
    case "update":
      return applyUpdate(state, message, now);
    case "status":
      return { ...state, isTerminalLost: true, isStale: state.historyAt !== null };
  }
}

/** Sustituye a lo anterior. Al cambiar solo de temporalidad, las listas siguen siendo las actuales hasta que llegan. */
function applyHistory(state: LiveState, message: HistoryMessage, now: number): LiveState {
  const isSameSymbol = state.symbolKey === message.symbol_key;
  return {
    ...state,
    ...(state.isStale && EMPTY_COMMON),
    ...((state.isStale || !isSameSymbol) && EMPTY_SYMBOL),
    isTerminalLost: false,
    isStale: false,
    historyAt: now,
    lastMoveAt: state.isStale || !isSameSymbol ? null : state.lastMoveAt,
    lastMessageAt: now,
    symbolKey: message.symbol_key,
    instrument: message,
    lot: message.lot,
    lastBar: message.bars.at(-1) ?? null,
  };
}

/** Solo cambian los campos que vienen. */
function applyUpdate(state: LiveState, message: UpdateMessage, now: number): LiveState {
  const { symbolKey, timeframe } = state;
  const ofSymbol = <T extends { symbol: string }>(view: T | null | undefined, current: T | null): T | null =>
    view?.symbol === symbolKey ? view : current;
  return {
    ...state,
    lastMessageAt: now,
    isBrokerConnected: message.broker_connected ?? state.isBrokerConnected,
    ...(message.bars?.length && { lastBar: message.bars.at(-1) ?? null, lastMoveAt: now }),
    account: message.account ?? state.account,
    daily: message.daily ?? state.daily,
    signals: keepEqual(state.signals, message.signals, "id"),
    positions: keepEqual(state.positions, message.positions, "ticket"),
    telegram: message.telegram ?? state.telegram,
    patternsAgent: message.patterns_agent ?? state.patternsAgent,
    autoAgent: message.auto_agent ?? state.autoAgent,
    zonesAgent: message.zones_agent ?? state.zonesAgent,
    ictAgent: message.ict_agent ?? state.ictAgent,
    strategyAgents: message.strategy_agents ?? state.strategyAgents,
    backtest: message.backtest ?? state.backtest,
    closeAtAll: message.close_at_all ?? state.closeAtAll,
    watch: ofSymbol(message.watch, state.watch),
    levels: ofSymbol(message.levels, state.levels),
    zones: message.zones?.timeframe === timeframe ? ofSymbol(message.zones, state.zones) : state.zones,
  };
}

/** Conserva el objeto de lo que no ha cambiado, para no volver a dibujar su tarjeta. */
function keepEqual<T extends object>(
  current: readonly T[],
  next: readonly T[] | null | undefined,
  key: keyof T,
): readonly T[] {
  if (!next) return current;
  const known = new Map(current.map((item) => [item[key], item]));
  return next.map((item) => {
    const before = known.get(item[key]);
    return before && JSON.stringify(before) === JSON.stringify(item) ? before : item;
  });
}

/** Lo que devuelve una petición. Si ya se mira otro símbolo, sus listas no valen. */
export function applyResponse(
  state: LiveState,
  symbol: string | null,
  response: { signals?: SignalItem[]; positions?: PositionItem[]; telegram?: TelegramView },
): LiveState {
  const isCurrent = symbol === state.symbolKey;
  return {
    ...state,
    telegram: response.telegram ?? state.telegram,
    ...(isCurrent && {
      signals: response.signals ?? state.signals,
      positions: response.positions ?? state.positions,
    }),
  };
}

// ---------- Lecturas ----------

/** Mientras no se sepa qué cuenta es, se avisa como si fuera real. */
export const isRealAccount = (state: LiveState): boolean => state.account?.demo !== true;

/** Los precios que se ven no son los de ahora. */
export const isShowingOldData = (state: LiveState): boolean => state.isStale || !state.isBrokerConnected;

/** Sin conexión no se envían órdenes: se decidirían con datos de antes. */
export const canSendOrders = (state: LiveState): boolean => state.socket === "open" && !state.isStale;

export const digitsOf = (state: LiveState): number => state.instrument?.digits ?? 2;

/** Las operaciones de Telegram son del símbolo principal. */
export const isMainSymbol = (state: Pick<LiveState, "instrument" | "symbolKey">): boolean =>
  state.instrument !== null && state.symbolKey === state.instrument.main_symbol;

const IDLE_AFTER_MS = 60_000;

export type ConnectionStatus = "connecting" | "live" | "idle" | "offline";

export function connectionStatus(state: LiveState, now: number): ConnectionStatus {
  if (state.socket === "closed" || state.isTerminalLost || !state.isBrokerConnected) return "offline";
  const since = state.lastMoveAt ?? state.historyAt;
  if (since === null || state.isStale) return "connecting";
  if (now - since >= IDLE_AFTER_MS) return "idle";
  return state.lastMoveAt === null ? "connecting" : "live";
}

export function connectionText(state: LiveState, now: number): string {
  if (state.socket === "connecting") return "Conectando…";
  if (state.socket === "closed") return "Sin conexión con el servidor local · reintentando…";
  if (state.isTerminalLost) return "MetaTrader 5 cerrado o no responde · reintentando…";
  if (!state.isBrokerConnected) return "El terminal no está conectado al servidor de Vantage";
  const texts = {
    live: "En vivo",
    idle: "Sin movimiento en el último minuto (¿mercado cerrado?)",
    connecting: "Esperando precios…",
    offline: "",
  };
  return texts[connectionStatus(state, now)];
}
