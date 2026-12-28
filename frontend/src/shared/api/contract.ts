/* Generado con `npm run contract` a partir del backend. No se edita a mano. */

export interface Contract {
  routes: {
    "GET /api/health": {
      path: {};
      query: {};
      response: HealthResponse;
    };
    "GET /api/lot": {
      path: {};
      query: {
        symbol?: string | null;
      };
      response: LotResponse;
    };
    "PUT /api/lot": {
      path: {};
      query: {
        symbol?: string | null;
      };
      body: LotRequest;
      response: LotResponse;
    };
    "GET /api/daily/month": {
      path: {};
      query: {
        year: number;
        month: number;
      };
      response: DailyResponse;
    };
    "POST /api/daily/refresh": {
      path: {};
      query: {};
      response: DailyResponse;
    };
    "PUT /api/close-at-all": {
      path: {};
      query: {
        symbol?: string | null;
      };
      body: CloseAtRequest;
      response: CloseAtAllResponse;
    };
    "PUT /api/signals/{signal_id}/close-at": {
      path: {
        signal_id: string;
      };
      query: {
        symbol?: string | null;
      };
      body: CloseAtRequest;
      response: SignalsResponse;
    };
    "PUT /api/signals/{signal_id}/levels": {
      path: {
        signal_id: string;
      };
      query: {
        symbol?: string | null;
      };
      body: LevelsRequest;
      response: SignalsResponse;
    };
    "POST /api/signals/{signal_id}/{action}": {
      path: {
        signal_id: string;
        action: ("accept" | "close") | ("reject" | "decline" | "dismiss");
      };
      query: {
        symbol?: string | null;
      };
      response: SignalsResponse;
    };
    "PUT /api/telegram/{trade_id}/close-at": {
      path: {
        trade_id: string;
      };
      query: {};
      body: CloseAtRequest;
      response: TelegramResponse;
    };
    "PUT /api/telegram/{trade_id}/levels": {
      path: {
        trade_id: string;
      };
      query: {};
      body: LevelsRequest;
      response: TelegramResponse;
    };
    "POST /api/telegram/{trade_id}/close": {
      path: {
        trade_id: string;
      };
      query: {};
      response: TelegramResponse;
    };
    "POST /api/positions/open": {
      path: {};
      query: {
        symbol?: string | null;
      };
      body: ManualOrderRequest;
      response: ManualOrderResponse;
    };
    "POST /api/positions/{ticket}/close": {
      path: {
        ticket: number;
      };
      query: {
        symbol?: string | null;
      };
      response: PositionsResponse;
    };
    "PUT /api/positions/{ticket}/levels": {
      path: {
        ticket: number;
      };
      query: {
        symbol?: string | null;
      };
      body: LevelsRequest;
      response: PositionsResponse;
    };
    "POST /api/close-trades": {
      path: {};
      query: {
        symbol?: string | null;
      };
      body: CloseTradesRequest;
      response: CloseTradesResponse;
    };
    "PUT /api/agents/{name}": {
      path: {
        name: string;
      };
      query: {};
      body: AgentRequest;
      response: AgentsResponse;
    };
    "GET /api/history": {
      path: {};
      query: {};
      response: HistoryResponse;
    };
    "GET /api/bars": {
      path: {};
      query: {
        timeframe: string;
        before: number;
        count?: number;
        symbol?: string | null;
      };
      response: OlderBarsResponse;
    };
    "GET /api/trade-bars": {
      path: {};
      query: {
        symbol: string;
        start: number;
        end?: number | null;
        timeframe?: string | null;
      };
      response: TradeBarsResponse;
    };
    "GET /api/fibonacci": {
      path: {};
      query: {
        timeframe?: string;
      };
      response: FibonacciResponse;
    };
  };
  message: HistoryMessage | UpdateMessage | StatusMessage;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "HealthResponse".
 */
export interface HealthResponse {
  status: "ok";
}
/**
 * Lotaje de un símbolo y los que admite el broker.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "LotResponse".
 */
export interface LotResponse {
  symbol: string;
  lot: number;
  min: number;
  max: number;
  step: number;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "LotRequest".
 */
export interface LotRequest {
  lot: number;
}
/**
 * De la cuenta: todo, lo abierto desde el celular y lo del agente de Telegram. `operated`: señales operadas.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "DailyResponse".
 */
export interface DailyResponse {
  all: DailyGroup;
  mobile: DailyGroup;
  telegram: DailyGroup;
  operated: OperatedGroup;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "DailyGroup".
 */
export interface DailyGroup {
  days: Day[];
  currency: string;
}
/**
 * `date`: AAAA-MM-DD.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Day".
 */
export interface Day {
  date: string;
  profit: number;
  trades: number;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "OperatedGroup".
 */
export interface OperatedGroup {
  days: OperatedDay[];
  currency: string;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "OperatedDay".
 */
export interface OperatedDay {
  date: string;
  profit: number;
  trades: number;
  won: number;
  lost: number;
  no_result: number;
}
/**
 * 1, 2 o 3; null: el último TP.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CloseAtRequest".
 */
export interface CloseAtRequest {
  tp?: number | null;
}
/**
 * `close_at_all`: TP elegido por símbolo; `errors`: las operaciones que no se pudieron cambiar.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CloseAtAllResponse".
 */
export interface CloseAtAllResponse {
  close_at_all: {
    [k: string]: number;
  };
  errors: string[];
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "SignalsResponse".
 */
export interface SignalsResponse {
  signals: SignalItem[];
}
/**
 * Señal del bot. `stage`: TP tocados; `close_at`: TP en el que se cierra entera (null: el último); `in_doubt`: se
 * envió su orden y no se sabe si entró: no se puede aceptar ni rechazar, y `note` lo explica.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "SignalItem".
 */
export interface SignalItem {
  id: string;
  timeframe: string;
  setup: string;
  setup_name: string;
  side: "long" | "short";
  bar_time: number;
  entry: number;
  sl: number;
  tp: number;
  probability: number | null;
  samples: number | null;
  status: "pending" | "missed" | "accepted" | "rejected" | "declined" | "archived" | "dropped";
  outcome: ("won" | "lost" | "no_result" | "closed") | null;
  outcome_time: number | null;
  lot: number | null;
  pnl: number | null;
  ticket: number | null;
  open_time: number | null;
  live_pnl: number | null;
  zone: SignalZone | null;
  agent: string | null;
  note: string | null;
  symbol: string;
  tp1: number | null;
  stage: number;
  tps: number[] | null;
  close_at: number | null;
  prob_open: number | null;
  prob_live: number | null;
  prob_target: number | null;
  confirm: string | null;
  in_doubt: boolean;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "SignalZone".
 */
export interface SignalZone {
  tf: string;
  kind: "ob" | "fvg";
  start: number;
  bottom: number;
  top: number;
}
/**
 * Precios nuevos del SL y del TP de una posición; null: el que tenga.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "LevelsRequest".
 */
export interface LevelsRequest {
  sl?: number | null;
  tp?: number | null;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TelegramResponse".
 */
export interface TelegramResponse {
  telegram: TelegramView;
}
/**
 * `profile`: en qué parecen basarse los canales.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TelegramView".
 */
export interface TelegramView {
  agent: TelegramAgent;
  items: TelegramItem[];
  profile: Profile | null;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TelegramAgent".
 */
export interface TelegramAgent {
  status: string;
  message: string;
  channels: string[];
  enabled: boolean;
}
/**
 * Señal de un canal y su operación. `reason`: por qué no se operó; `cur_sl` y `cur_tp`: los de ahora; `fixes`:
 * correcciones hechas al leer el mensaje.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TelegramItem".
 */
export interface TelegramItem {
  id: string;
  channel: string;
  posted: number;
  status: "waiting" | "executing" | "open" | "closed" | "skipped" | "expired";
  side: "long" | "short";
  zone: [number, number] | null;
  sl: number | null;
  tps: number[];
  setup_no: number | null;
  reason: string | null;
  ticket: number | null;
  entry: number | null;
  lot: number | null;
  open_time: number | null;
  stage: number;
  cur_sl: number | null;
  cur_tp: number | null;
  live_pnl: number | null;
  note: string | null;
  fixes: string | null;
  close_at: number | null;
  prob_open: number | null;
  prob_live: number | null;
  prob_target: number | null;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Profile".
 */
export interface Profile {
  signals: number;
  matched: number;
  traits: TraitShare[];
  style: StyleTrait[];
  tp1_rate: number | null;
  tp1_known?: number;
  random_tp1_rate: number | null;
  from: number | null;
  to: number | null;
}
/**
 * Parte de las señales y de los momentos al azar que tienen el rasgo. `z`: prueba z de dos proporciones.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TraitShare".
 */
export interface TraitShare {
  key: string;
  name: string;
  telegram: number;
  random: number;
  z: number;
}
/**
 * Rasgo que distingue al canal. `more`: aparece más que al azar.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "StyleTrait".
 */
export interface StyleTrait {
  key: string;
  name: string;
  more: boolean;
  telegram: number;
  random: number;
}
/**
 * Operación abierta a mano en la página: compra o venta, lotaje, SL y TP en precio. Sin SL ni TP: a 40 pips y
 * 1:1,5; con uno solo, el otro guarda esa proporción.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ManualOrderRequest".
 */
export interface ManualOrderRequest {
  side: "long" | "short";
  lot: number;
  sl?: number | null;
  tp?: number | null;
}
/**
 * `ticket`: el de la posición nueva, que sale entre las abiertas fuera del bot.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ManualOrderResponse".
 */
export interface ManualOrderResponse {
  positions: PositionItem[];
  ticket: number;
}
/**
 * Posición que no abrió el programa. `sl` y `tp` son 0 si no tiene.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "PositionItem".
 */
export interface PositionItem {
  ticket: number;
  side: "long" | "short";
  volume: number;
  entry: number;
  sl: number;
  tp: number;
  profit: number;
  time: number;
  origin: "desktop" | "mobile" | "web" | "expert" | "other";
  prob_live: number | null;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "PositionsResponse".
 */
export interface PositionsResponse {
  positions: PositionItem[];
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CloseTradesRequest".
 */
export interface CloseTradesRequest {
  which: "all" | "profit" | "loss";
}
/**
 * `gone`: las que tocaron su SL o su TP justo antes.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CloseTradesResponse".
 */
export interface CloseTradesResponse {
  closed: number;
  pnl: number;
  gone: number;
  errors: CloseFailure[];
  signals: SignalItem[];
  positions: PositionItem[];
  telegram: TelegramView;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "CloseFailure".
 */
export interface CloseFailure {
  tickets: number[];
  message: string;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "AgentRequest".
 */
export interface AgentRequest {
  enabled: boolean;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "AgentsResponse".
 */
export interface AgentsResponse {
  telegram: TelegramView;
  zones_agent: ZonesAgent;
  ict_agent: IctAgent;
  strategy_agents: StrategyAgent[];
  auto_agent: AutoAgent;
  patterns_agent: PatternsAgent;
}
/**
 * `count` y `counts`: zonas vigentes, en total y por símbolo.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ZonesAgent".
 */
export interface ZonesAgent {
  enabled: boolean;
  ready: boolean;
  days: number;
  timeframes: string[];
  entry_timeframes: string[];
  gate: ("rentable" | "no_perdedora") | null;
  max_spread_atr: number;
  exit: ExitParameters;
  count: number;
  counts: {
    [k: string]: number;
  };
  min_checks: number;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ExitParameters".
 */
export interface ExitParameters {
  sl_atr: number;
  tp_atr: number[];
  tp_count: number;
  trail_atr: number;
  trail_from: number;
}
/**
 * `session`: horas de Nueva York en las que busca entradas; `symbols`: los de oro, los únicos que opera.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "IctAgent".
 */
export interface IctAgent {
  enabled: boolean;
  gate: ("rentable" | "no_perdedora") | null;
  symbols: string[];
  timeframe: string;
  session: number[];
  target_r: number;
  break_even_r: number;
}
/**
 * Agente de una estrategia de YouTube. `symbols`: los de la cuenta que opera; `close_hour`: hora de Nueva York a la
 * que cierra lo que siga abierto, si la tiene.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "StrategyAgent".
 */
export interface StrategyAgent {
  agent:
    | "patterns"
    | "telegram"
    | "zones"
    | "ict"
    | "caja"
    | "apertura935"
    | "rsi_soporte"
    | "ema_pullback"
    | "ema_pivotes"
    | "auto";
  name: string;
  video: string;
  enabled: boolean;
  gate: ("rentable" | "no_perdedora") | null;
  symbols: string[];
  timeframe: string;
  close_hour: number | null;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "AutoAgent".
 */
export interface AutoAgent {
  enabled: boolean;
  min_probability: number | null;
  min_samples: number;
  gate: ("rentable" | "no_perdedora") | null;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "PatternsAgent".
 */
export interface PatternsAgent {
  enabled: boolean;
  timeframes: string[];
  rsi_on: boolean;
  max_spread_atr: number;
  exit: ExitParameters;
  setups: {
    [k: string]: string;
  };
}
/**
 * `digits` y `symbols` (nombre en la configuración), por el nombre en el broker; `now`: hora del servidor.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "HistoryResponse".
 */
export interface HistoryResponse {
  rows: HistoryItem[];
  currency: string;
  digits: {
    [k: string]: number;
  };
  symbols: {
    [k: string]: string;
  };
  now: number;
}
/**
 * Una operación. Las horas son las del servidor, salvo `open_utc` y `close_utc`. `detail` y `tps` solo vienen si el
 * programa sabe con qué señal se abrió.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "HistoryItem".
 */
export interface HistoryItem {
  position: number;
  symbol: string;
  side: "buy" | "sell";
  volume: number;
  open_time: number;
  entry: number;
  sl: number;
  tp: number;
  sl_open: number;
  tp_open: number;
  sl_tp_from: "close" | "open" | "now";
  close_time: number | null;
  exit: number | null;
  profit: number;
  opened_by:
    | (
        | "app"
        | "telegram"
        | "zones"
        | "ict"
        | "caja"
        | "apertura935"
        | "rsi_soporte"
        | "ema_pullback"
        | "ema_pivotes"
        | "auto"
      )
    | ("desktop" | "mobile" | "web" | "program");
  closed_by:
    | (
        | "app"
        | "telegram"
        | "zones"
        | "ict"
        | "caja"
        | "apertura935"
        | "rsi_soporte"
        | "ema_pullback"
        | "ema_pivotes"
        | "auto"
      )
    | ("desktop" | "mobile" | "web" | "program")
    | ("tp" | "sl" | "stopout")
    | null;
  magic: number;
  comment: string;
  open: boolean;
  strategy: string | null;
  strategy_name: string | null;
  timeframe: string | null;
  prob_open: number | null;
  prob_basis: ("estrategia" | "telegram" | "distancias") | null;
  prob_live: number | null;
  prob_target: number | null;
  open_utc: number | null;
  close_utc: number | null;
  detail?: string | null;
  tps?: number[] | null;
}
/**
 * `end`: no hay más. Entonces viene `max_bars`, las que deja leer el terminal.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "OlderBarsResponse".
 */
export interface OlderBarsResponse {
  symbol: string;
  timeframe: string;
  bars: Candle[];
  end: boolean;
  max_bars?: number | null;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Candle".
 */
export interface Candle {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
}
/**
 * `requested`: la temporalidad pedida; `wanted`: la que tocaba; `timeframe`: la que tiene velas. `partial`: no
 * llegan hasta la apertura.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TradeBarsResponse".
 */
export interface TradeBarsResponse {
  symbol: string;
  timeframe: string | null;
  requested: string | null;
  wanted: string;
  bars: Candle[];
  partial: boolean;
  now: number;
}
/**
 * `fib`: el impulso actual; `study`: cómo habría ido entrar en cada nivel, y `study_at`, cuándo se calculó.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "FibonacciResponse".
 */
export interface FibonacciResponse {
  symbol: string;
  name: string;
  digits: number;
  timeframe: string;
  fib: Fibonacci | null;
  bars: Candle[];
  params: LevelParameters;
  study: Study | null;
  study_at: number | null;
}
/**
 * `b_confirmed`: si B ya es un giro o aún es el extremo del tramo que se forma; `levels`: de A a la extensión
 * mayor; `now`: dónde está el último cierre, 0 en B y 1 en A (más de 1 si rompió A, menos de 0 si superó B).
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Fibonacci".
 */
export interface Fibonacci {
  dir: number;
  a: TimedPrice;
  b: TimedPrice;
  b_confirmed: boolean;
  atr: number | null;
  levels: FibonacciLevel[];
  now: number;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TimedPrice".
 */
export interface TimedPrice {
  time: number;
  price: number;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "FibonacciLevel".
 */
export interface FibonacciLevel {
  kind: "edge" | "retracement" | "extension";
  ratio: number;
  price: number;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "LevelParameters".
 */
export interface LevelParameters {
  pivot: number;
  sr_bars: number;
  sr_tolerance: number;
  sr_min_touches: number;
  sr_per_side: number;
  zigzag_atr: number;
  retracements: number[];
  extensions: number[];
  study_levels: number[];
  control_levels: number[];
  targets: number[];
  max_bars: {
    [k: string]: number;
  };
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Study".
 */
export interface Study {
  tf: string;
  bars: number;
  from: number | null;
  to: number | null;
  impulses: number;
  rows: StudyRow[];
}
/**
 * Un nivel de entrada. `fib`: si es de Fibonacci o de control.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "StudyRow".
 */
export interface StudyRow {
  ratio: number;
  fib: boolean;
  trades: number;
  targets: StudyTarget[];
}
/**
 * `hit`: parte de las operaciones que ganan; `avg_r`: resultado medio en R; `break_even`: aciertos que hacen falta
 * para no perder, sin costes.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "StudyTarget".
 */
export interface StudyTarget {
  ratio: number;
  hit: number | null;
  avg_r: number | null;
  break_even: number;
}
/**
 * Lo primero que llega, también tras recuperar la conexión: la página empieza de cero con esto. `symbol`: nombre en
 * el broker; `utc_offset`: horas que el servidor va por delante de UTC; `version`: de la página que lo entiende.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "HistoryMessage".
 */
export interface HistoryMessage {
  type: "history";
  version: number;
  symbol: string;
  symbol_key: string;
  main_symbol: string;
  symbols: SymbolName[];
  digits: number;
  lot: LotResponse;
  timeframe: string;
  bars: Candle[];
  utc_offset: number;
}
/**
 * `key`: en la configuración; `name`: en el broker.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "SymbolName".
 */
export interface SymbolName {
  key: string;
  name: string;
}
/**
 * Solo trae los campos que han cambiado, cada uno entero; los demás no vienen. `bars`: las últimas velas, que
 * sustituyen a las de la misma hora; `broker_connected`: si el terminal está conectado al broker; `alerts`: avisos
 * nuevos.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "UpdateMessage".
 */
export interface UpdateMessage {
  type: "update";
  broker_connected?: boolean | null;
  bars?: Candle[] | null;
  account?: Account | null;
  daily?: DailyResponse | null;
  signals?: SignalItem[] | null;
  positions?: PositionItem[] | null;
  telegram?: TelegramView | null;
  auto_agent?: AutoAgent | null;
  patterns_agent?: PatternsAgent | null;
  backtest?: BacktestView | null;
  zones_agent?: ZonesAgent | null;
  ict_agent?: IctAgent | null;
  strategy_agents?: StrategyAgent[] | null;
  zones?: ZonesView | null;
  watch?: WatchView | null;
  levels?: LevelsView | null;
  close_at_all?: {
    [k: string]: number;
  } | null;
  alerts?: (SignalAlert | TelegramAlert)[] | null;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Account".
 */
export interface Account {
  balance: number;
  equity: number;
  currency: string;
  demo: boolean;
}
/**
 * `symbols`: por símbolo, solo los ya calculados; `telegram`: por canal.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "BacktestView".
 */
export interface BacktestView {
  ready: boolean;
  gate: ("rentable" | "no_perdedora") | null;
  require_telegram: boolean;
  min_trades: number;
  confidence: number;
  bootstrap: number;
  random_runs: number;
  symbols: {
    [k: string]: StrategyResult[];
  };
  telegram: StrategyResult[];
}
/**
 * `tp1`: parte de los trades que llegaron a TP1.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "StrategyResult".
 */
export interface StrategyResult {
  trades: number;
  total: number;
  halves: number[];
  p_profit: number | null;
  p_random: number | null;
  avg: number | null;
  win: number | null;
  p5: number | null;
  p50: number | null;
  p95: number | null;
  dd95: number | null;
  verdict: "rentable" | "sin confirmar" | "no rentable";
  setup: string;
  tf: string;
  name: string;
  days: number;
  tp1: number | null;
}
/**
 * Zonas de la temporalidad que se mira, de los últimos `days` días.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ZonesView".
 */
export interface ZonesView {
  symbol: string;
  timeframe: string;
  days: number;
  zones: PublicZone[];
}
/**
 * Zona tal como se envía a la gráfica.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "PublicZone".
 */
export interface PublicZone {
  id: string;
  tf: string;
  kind: "ob" | "fvg";
  side: "long" | "short";
  bottom: number;
  top: number;
  start: number;
  end: number | null;
}
/**
 * Qué esperan los patrones, y la tendencia de cada temporalidad.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "WatchView".
 */
export interface WatchView {
  symbol: string;
  items: WatchItem[];
  trends: {
    [k: string]: Trend;
  };
}
/**
 * Lo que espera un lado de una estrategia. `wait`: si ahora puede salir; `level`: el precio que vigila; `text`: qué
 * falta, o por qué no espera nada; `short`: lo mismo en pocas palabras.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "WatchItem".
 */
export interface WatchItem {
  agent: string;
  setup:
    | "pullback"
    | "rsi"
    | "breakout"
    | "ob"
    | "fvg"
    | "ict"
    | "caja"
    | "apertura935"
    | "rsi_soporte"
    | "ema_pullback"
    | "ema_pivotes";
  name: string;
  tf: string;
  side: "long" | "short";
  wait: boolean;
  level: number | null;
  text: string;
  short: string;
}
/**
 * `dir`: +1 alcista, -1 bajista, 0 sin tendencia; `bars`: velas que lleva así; `fast`, `slow` y `slow_before`: la
 * EMA20, la EMA50 y la EMA50 de TREND_SLOPE_BARS velas antes.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "Trend".
 */
export interface Trend {
  dir: number;
  bars: number;
  fast: number;
  slow: number;
  slow_before: number;
  text: string;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "LevelsView".
 */
export interface LevelsView {
  symbol: string;
  timeframes: {
    [k: string]: ChartLevels;
  };
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ChartLevels".
 */
export interface ChartLevels {
  sr: SupportResistance[];
  fib: Fibonacci | null;
}
/**
 * `last`: hora del último swing del nivel.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "SupportResistance".
 */
export interface SupportResistance {
  role: "support" | "resistance";
  price: number;
  touches: number;
  last: number;
}
/**
 * Señal nueva de un símbolo que no es el que se mira. `ttl`: segundos que se muestra.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "SignalAlert".
 */
export interface SignalAlert {
  id: string;
  timeframe: string;
  setup: string;
  setup_name: string;
  side: "long" | "short";
  bar_time: number;
  entry: number;
  sl: number;
  tp: number;
  probability: number | null;
  samples: number | null;
  status: "pending" | "missed" | "accepted" | "rejected" | "declined" | "archived" | "dropped";
  outcome: ("won" | "lost" | "no_result" | "closed") | null;
  outcome_time: number | null;
  lot: number | null;
  pnl: number | null;
  ticket: number | null;
  open_time: number | null;
  live_pnl: number | null;
  zone: SignalZone | null;
  agent: string | null;
  note: string | null;
  symbol: string;
  tp1: number | null;
  stage: number;
  tps: number[] | null;
  close_at: number | null;
  prob_open: number | null;
  prob_live: number | null;
  prob_target: number | null;
  confirm: string | null;
  in_doubt: boolean;
  kind: "signal";
  digits: number;
  ttl: number;
}
/**
 * Señal nueva de Telegram, si no se mira el símbolo principal.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "TelegramAlert".
 */
export interface TelegramAlert {
  id: string;
  channel: string;
  posted: number;
  status: "waiting" | "executing" | "open" | "closed" | "skipped" | "expired";
  side: "long" | "short";
  zone: [number, number] | null;
  sl: number | null;
  tps: number[];
  setup_no: number | null;
  reason: string | null;
  ticket: number | null;
  entry: number | null;
  lot: number | null;
  open_time: number | null;
  stage: number;
  cur_sl: number | null;
  cur_tp: number | null;
  live_pnl: number | null;
  note: string | null;
  fixes: string | null;
  close_at: number | null;
  prob_open: number | null;
  prob_live: number | null;
  prob_target: number | null;
  kind: "telegram";
  symbol: string;
  digits: number;
  ttl: number;
}
/**
 * Se perdió la conexión con MetaTrader.
 *
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "StatusMessage".
 */
export interface StatusMessage {
  type: "status";
  message: string;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ErrorResponse".
 */
export interface ErrorResponse {
  detail: string;
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "HTTPValidationError".
 */
export interface HTTPValidationError {
  detail?: ValidationError[];
}
/**
 * This interface was referenced by `Contract`'s JSON-Schema
 * via the `definition` "ValidationError".
 */
export interface ValidationError {
  loc: (string | number)[];
  msg: string;
  type: string;
  input?: unknown;
  ctx?: {};
}
