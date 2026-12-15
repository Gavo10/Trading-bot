import type { HistoryItem, TradeBarsResponse } from "@/shared/api/contract";
import { percent } from "@/shared/lib/format";
import { type Clock, closedByLabel, momentText, openedByLabel } from "@/shared/trading/history";
import { priceOrDash, priceText } from "./historyText";
import type { TradeView } from "./tradeView";

const MAX_BARS_ADVICE = "«Máx. barras» en Herramientas › Opciones › Gráficos";
export const NO_BARS_TEXT = `MetaTrader no tiene velas de esa fecha en ninguna temporalidad (sube ${MAX_BARS_ADVICE}).`;

export const sideText = (row: HistoryItem): string => (row.side === "buy" ? "Compra" : "Venta");

function durationText(seconds: number): string {
  const minutes = Math.max(0, Math.round(seconds / 60));
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ${minutes % 60} min`;
  return `${Math.floor(hours / 24)} d ${hours % 24} h`;
}

/** «#123 · 0.01 lotes · Ejecutar solas · RSI M15» */
export function tradeSubtitle(row: HistoryItem): string {
  const opened = openedByLabel(row.opened_by);
  return [`#${row.position}`, `${row.volume.toFixed(2)} lotes`, opened, row.detail].filter(Boolean).join(" · ");
}

/** En qué temporalidad se ve, por qué y con qué hora. */
export function barsNote(data: TradeBarsResponse, clock: Clock): string {
  if (data.timeframe && data.timeframe !== data.wanted) {
    return `MetaTrader ya no tiene velas de ${data.wanted} de esa fecha: se ve en ${data.timeframe}.`;
  }
  if (data.partial) return `MetaTrader no tiene velas desde la apertura: sube ${MAX_BARS_ADVICE}.`;
  const reason = data.requested ? "Temporalidad elegida" : "Temporalidad según lo que duró";
  return `${reason} · ${clock === "local" ? "hora de Ciudad de México" : "hora del servidor"}`;
}

export interface Detail {
  label: string;
  value: string;
  note: string | null;
}

interface DetailContext {
  digits: number | undefined;
  clock: Clock;
  /** La hora del servidor. */
  now: number;
}

/** La operación en texto, debajo de la gráfica. */
export function tradeDetails(row: HistoryItem, view: TradeView, { digits, clock, now }: DetailContext): Detail[] {
  const price = (value: number) => priceText(value, digits);
  const withDistance = (level: number) => {
    const distance = row.side === "buy" ? level - row.entry : row.entry - level;
    return `${price(level)} (${distance >= 0 ? "+" : "−"}${price(Math.abs(distance))})`;
  };
  const otherTargets = [
    ...view.targets.map((target) => `TP${target.index} ${price(target.price)}`),
    ...(view.finalTp === null ? [] : [`movido a ${price(view.finalTp)}`]),
  ];
  const ratio = view.boxSl !== null && view.boxTp !== null && Math.abs(view.boxTp - row.entry) / Math.abs(row.entry - view.boxSl);
  const detail = (label: string, value: string, note: string | null = null): Detail => ({ label, value, note });
  return [
    detail("Entrada", price(row.entry), momentText(clock, row.open_time, row.open_utc)),
    row.open
      ? detail("Cierre", "Sigue abierta", view.exit === null ? null : `ahora ${price(view.exit)}`)
      : detail(
          "Cierre",
          priceOrDash(row.exit, digits),
          `${momentText(clock, row.close_time, row.close_utc)} · ${closedByLabel(row.closed_by)}`,
        ),
    detail(
      "Stop loss",
      view.boxSl === null ? "Sin SL" : withDistance(view.boxSl),
      view.finalSl === null ? null : `movido a ${price(view.finalSl)}`,
    ),
    detail(
      view.boxTpIndex === null ? "Take profit" : `Take profit (TP${view.boxTpIndex})`,
      view.boxTp === null ? "Sin TP" : withDistance(view.boxTp),
      otherTargets.join(" · ") || null,
    ),
    ...(ratio !== false && Number.isFinite(ratio) ? [detail("Riesgo : beneficio", `1 : ${ratio.toFixed(2)}`)] : []),
    detail("Duración", durationText((row.close_time ?? now) - row.open_time), row.open ? "hasta ahora" : null),
    ...(row.prob_open === null ? [] : [detail("Prob. al abrir", percent(row.prob_open), "de llegar a TP1 antes que al SL")]),
  ];
}

/** Lo mismo, en una frase, para lectores de pantalla. */
export function tradeSummary(row: HistoryItem, view: TradeView, name: string, { digits, clock }: DetailContext): string {
  const opened = momentText(clock, row.open_time, row.open_utc);
  const closed = momentText(clock, row.close_time, row.close_utc);
  const end = row.open
    ? "sigue abierta"
    : `cierre ${priceOrDash(row.exit, digits)} (${closed}, ${closedByLabel(row.closed_by)})`;
  const level = (value: number | null) => (value === null ? "ninguno" : priceText(value, digits));
  return (
    `${sideText(row)} de ${name}: entrada ${priceText(row.entry, digits)} (${opened}), ${end}; ` +
    `SL ${level(view.boxSl)}; TP ${level(view.boxTp)}. El detalle está debajo de la gráfica.`
  );
}
