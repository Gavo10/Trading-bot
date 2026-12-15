import type { Candle, HistoryItem, TradeBarsResponse } from "@/shared/api/contract";
import { timeframeSeconds } from "@/shared/trading/timeframes";

interface Target {
  /** 1 es TP1. */
  index: number;
  price: number;
}

/**
 * Los niveles y las horas con los que se dibuja una operación. El recuadro lleva el SL y el TP con los que se abrió
 * (`boxSl`, `boxTp`); si luego se movieron, `finalSl` y `finalTp` son los últimos. Un nivel que no hay es null.
 */
export interface TradeView {
  opened: number;
  /** Cuándo se cerró; si sigue abierta, hasta donde llegan las velas. */
  closed: number;
  entry: number;
  exit: number | null;
  isOpen: boolean;
  profit: number;
  boxSl: number | null;
  boxTp: number | null;
  /** Qué TP de la escalera es el del recuadro. */
  boxTpIndex: number | null;
  /** Los demás TP de la escalera. */
  targets: readonly Target[];
  finalSl: number | null;
  finalTp: number | null;
}

/** Medio punto del símbolo: por debajo, dos precios son el mismo. */
const toleranceOf = (digits: number | undefined): number => 10 ** -(digits ?? 5) / 2;

const isSame = (a: number, b: number, digits: number | undefined): boolean => Math.abs(a - b) < toleranceOf(digits);

/** Sin las velas, de una operación abierta no se sabe el precio de ahora. */
export function tradeView(row: HistoryItem, data: TradeBarsResponse | null, digits: number | undefined): TradeView {
  const boxSl = row.sl_open || row.sl || null;
  const boxTp = row.tp_open || row.tp || null;
  const ladder = (row.tps ?? []).map((price, index) => ({ price, index: index + 1 }));
  const isBoxTp = (target: Target) => boxTp !== null && isSame(target.price, boxTp, digits);
  const isTpMoved = row.tp && boxTp !== null && !isSame(row.tp, boxTp, digits);
  const last = data?.bars.at(-1);
  return {
    opened: row.open_time,
    closed: row.close_time ?? lastMoment(data, last) ?? row.open_time,
    entry: row.entry,
    exit: row.open ? (last?.close ?? null) : row.exit || null,
    isOpen: row.open,
    profit: row.profit,
    boxSl,
    boxTp,
    boxTpIndex: ladder.find(isBoxTp)?.index ?? null,
    targets: ladder.filter((target) => !isBoxTp(target)),
    finalSl: row.sl && boxSl !== null && !isSame(row.sl, boxSl, digits) ? row.sl : null,
    finalTp: isTpMoved && !ladder.some((target) => isSame(target.price, row.tp, digits)) ? row.tp : null,
  };
}

function lastMoment(data: TradeBarsResponse | null, last: Candle | undefined): number | null {
  if (!data?.timeframe || !last) return null;
  return Math.min(data.now, last.time + timeframeSeconds(data.timeframe));
}

/** Los precios que tienen que verse siempre. */
export const viewPrices = (view: TradeView): number[] =>
  [view.entry, view.exit, view.boxSl, view.boxTp, view.finalSl, view.finalTp, ...view.targets.map(({ price }) => price)].filter(
    (price) => price !== null,
  );

export interface PriceLabel {
  price: number;
  tone: "up" | "down" | "ink";
  title: string;
}

/** Las etiquetas del eje de precios. Las que caen en el mismo precio van juntas: «SL final · Cierre». */
export function priceLabels(view: TradeView, digits: number | undefined): PriceLabel[] {
  const labels: PriceLabel[] = [];
  const add = (price: number | null, tone: PriceLabel["tone"], title: string) => {
    if (price === null) return;
    const same = labels.find((label) => isSame(label.price, price, digits));
    if (same) same.title += ` · ${title}`;
    else labels.push({ price, tone, title });
  };
  add(view.entry, "ink", "Entrada");
  add(view.boxTp, "up", view.boxTpIndex === null ? "TP" : `TP${view.boxTpIndex}`);
  for (const { price, index } of view.targets) add(price, "up", `TP${index}`);
  add(view.finalTp, "up", "TP final");
  add(view.boxSl, "down", "SL");
  add(view.finalSl, "down", "SL final");
  if (!view.isOpen) add(view.exit, "ink", "Cierre");
  return labels;
}

/**
 * La posición de una hora en las velas cargadas: dentro de una vela, la parte que ya había pasado. Antes de la primera y
 * después de la última sigue al paso de la temporalidad. `bars` no puede estar vacío.
 */
export function positionInBars(bars: readonly Candle[], step: number, time: number): number {
  const index = bars.findLastIndex((bar) => bar.time <= time);
  const bar = bars[Math.max(index, 0)];
  if (!bar) return 0;
  const passed = (time - bar.time) / step;
  return index < 0 || index === bars.length - 1 ? Math.max(index, 0) + passed : index + Math.min(passed, 1);
}
