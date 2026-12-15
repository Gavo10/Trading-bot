import { percent, plural } from "@/shared/lib/format";
import type { Mode } from "@/shared/live/state";
import { type Clock, PERIOD_TEXT, money, openText } from "@/shared/trading/history";
import type { AgentBoard } from "./board";
import { ANALYZED_AGENTS } from "./choice";
import { type Stats, sumProfit } from "./stats";

export const closedText = (count: number): string =>
  count === 1 ? "1 operación cerrada" : `${count} operaciones cerradas`;

/** Sin saber aún el modo, no se dice de dónde sale. */
export function analysisTitle(mode: Mode | undefined): string {
  const title = "Análisis por agente";
  if (mode === undefined) return title;
  return `${title} · ${mode === "simulado" ? "resultado de las operaciones simuladas" : "resultado real en MetaTrader"}`;
}

/** Lo que de verdad pasó, frente a la probabilidad que se le dio. En simulado no es dinero real. */
export const successLabel = (mode: Mode | undefined): string => (mode === "operar" ? "Éxito real" : "Éxito");

const RESULT_NOTES: Readonly<Record<Mode, string>> = {
  operar: "El resultado es el real de MetaTrader, con comisión y swap. ",
  simulado: "El resultado es simulado, sin comisión ni swap. ",
};

export function analysisNote(board: AgentBoard, clock: Clock, mode: Mode | undefined): string {
  const { name } = ANALYZED_AGENTS[board.agent];
  const { closed, open, isNarrowed, filters, total, totalClosed } = board;
  if (!total) {
    return `«${name}» aún no ha abierto ninguna operación. Aquí verás su resultado en cuanto cierre la primera.`;
  }
  const isFiltered = isNarrowed || filters.period !== "all";
  if (!closed.length) {
    const openNow = open.length ? ` (${openText(open.length)})` : "";
    return `Ninguna operación cerrada${isFiltered ? " con estos filtros" : ""}${openNow}.`;
  }
  return (
    `${name}: ${closedText(closed.length)}${PERIOD_TEXT[filters.period]}${isNarrowed ? " con estos filtros" : ""}` +
    `${isFiltered ? ` (${totalClosed} en total)` : ""}. ${mode ? RESULT_NOTES[mode] : ""}` +
    `${clock === "local" ? "Horas de Ciudad de México." : "Horas del servidor de Vantage."} Se actualiza cada 10 s.`
  );
}

export function resultDetail({ stats, open }: AgentBoard, currency: string): string {
  const openNow = open.length
    ? ` · ${openText(open.length)} ahora (${money(sumProfit(open), currency)} sin cerrar)`
    : "";
  return `en ${closedText(stats.count)}${openNow}`;
}

export const successDetail = ({ won, even, lost }: Stats): string =>
  [plural(won, "ganada"), even ? `${even} en cero` : "", plural(lost, "perdida")].filter(Boolean).join(" · ");

/** La probabilidad es la de llegar a TP1 antes que al SL: las que quedaron en cero también llegaron. */
export function oddsDetail({ count, odds }: Stats): string {
  if (!odds) return "Sin probabilidad registrada";
  const reached = (odds.won + odds.even) / odds.count;
  const difference = Math.round(reached * 100) - Math.round(odds.average * 100);
  return [
    odds.count < count ? `en ${odds.count} de ${count}; ` : "",
    `ganaron el ${percent(odds.won / odds.count)}`,
    odds.even ? `; con las que quedaron en cero, el ${percent(reached)}` : "",
    difference ? ` (${Math.abs(difference)} puntos ${difference > 0 ? "más" : "menos"})` : " (igual)",
  ].join("");
}

export function averageDetail({ averageWin, averageLoss }: Stats, currency: string): string {
  const parts = [
    averageWin === null ? "" : `ganadas ${money(averageWin, currency)}`,
    averageLoss === null ? "" : `perdidas ${money(averageLoss, currency)}`,
  ];
  return `${parts.filter(Boolean).join(" · ")} en promedio`;
}
