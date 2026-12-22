import type { PositionItem, SignalItem, TelegramItem } from "../api/contract";
import { type LiveState, isMainSymbol } from "../live/state";
import { PATTERN_TIMEFRAMES, ZONE_ENTRY_TIMEFRAMES, timeframeSeconds } from "./timeframes";

/** Identificadores de las tarjetas y de los dibujos: los tickets y los de Telegram no chocan con los de las señales. */
export const positionId = (position: Pick<PositionItem, "ticket">): string => `pos-${position.ticket}`;
export const telegramId = (item: Pick<TelegramItem, "id">): string => `tg-${item.id}`;

/** Con la orden ejecutada y sin cerrar. */
export const isOpenSignal = (signal: SignalItem): boolean =>
  signal.status === "accepted" && signal.ticket !== null && signal.outcome === null;

const NO_ITEMS: readonly TelegramItem[] = [];
export const visibleTelegram = (
  state: Pick<LiveState, "instrument" | "symbolKey" | "telegram">,
): readonly TelegramItem[] =>
  isMainSymbol(state) ? (state.telegram?.items ?? NO_ITEMS) : NO_ITEMS;

export type TradeLevel = "sl" | "tp";

/** Envía a MetaTrader el SL, el TP o los dos de una operación, soltados en la gráfica. True si se aceptó. */
export type MoveLevel = (id: string, levels: Partial<Record<TradeLevel, number>>) => Promise<boolean>;

/**
 * Una operación tal como se dibuja: un recuadro desde `start` hasta `end`. `sl` y `tp` son null si no tiene. `targets`:
 * los TP intermedios que faltan por tocar. `tpName`: «TP» o, en las del bot, cuál de los tres es. `canMove`: está
 * abierta y su SL y su TP se pueden arrastrar.
 */
export interface ChartTrade {
  id: string;
  side: "long" | "short";
  start: number;
  end: number;
  entry: number;
  sl: number | null;
  tp: number | null;
  tpName: string;
  targets: readonly { name: string; price: number }[];
  canMove: boolean;
}

// Lo que suele durar una operación: 12 velas de su temporalidad las del bot y 30 minutos las demás (scalping).
const WINDOW_BARS = 12;
const WINDOW_SECONDS = 30 * 60;
const BOT_TIMEFRAMES = new Set([...PATTERN_TIMEFRAMES, ...ZONE_ENTRY_TIMEFRAMES]);

function signalTrade(signal: SignalItem): ChartTrade {
  const start = signal.open_time ?? signal.bar_time;
  const isDayTrade = BOT_TIMEFRAMES.has(signal.timeframe);
  const ladder = signal.tps && signal.tps.length > 1 ? signal.tps : null;
  const last = signal.close_at ?? ladder?.length ?? 1;
  return {
    id: signal.id,
    side: signal.side,
    start,
    end: start + (isDayTrade ? WINDOW_BARS * timeframeSeconds(signal.timeframe) : WINDOW_SECONDS),
    entry: signal.entry,
    sl: signal.sl || null,
    tp: signal.tp || null,
    tpName: ladder ? `TP${last}` : "TP",
    targets: (ladder ?? [])
      .slice(0, last - 1)
      .map((price, index) => ({ name: `TP${index + 1}`, price }))
      .slice(signal.stage),
    canMove: isOpenSignal(signal) && !signal.in_doubt,
  };
}

/** `step`: segundos de una vela de la gráfica. Estas operaciones empiezan al principio de la suya. */
function scalpTrade(
  trade: Pick<ChartTrade, "id" | "side" | "entry"> & { openTime: number; sl: number | null; tp: number | null },
  step: number,
): ChartTrade {
  const { openTime, sl, tp, ...rest } = trade;
  const start = openTime - (openTime % step);
  return {
    ...rest,
    start,
    end: start + WINDOW_SECONDS,
    sl: sl || null,
    tp: tp || null,
    tpName: "TP",
    targets: [],
    canMove: true,
  };
}

/** Las operaciones en curso del símbolo: las aceptadas, las abiertas fuera del bot y las de Telegram. */
export function chartTrades(
  { signals, positions, telegram }: Pick<LiveState, "signals" | "positions"> & { telegram: readonly TelegramItem[] },
  step: number,
): ChartTrade[] {
  return [
    ...signals.filter((signal) => signal.status === "accepted").map(signalTrade),
    ...positions.map(({ side, entry, sl, tp, time, ...position }) =>
      scalpTrade({ id: positionId(position), side, entry, sl, tp, openTime: time }, step),
    ),
    ...telegram.flatMap((item) =>
      item.status === "open" && item.entry !== null && item.open_time !== null
        ? scalpTrade(
            {
              id: telegramId(item),
              side: item.side,
              entry: item.entry,
              sl: item.cur_sl ?? item.sl,
              tp: item.cur_tp,
              openTime: item.open_time,
            },
            step,
          )
        : [],
    ),
  ];
}
