import type { HistoryItem, HistoryResponse } from "@/shared/api/contract";
import { percent, plural } from "@/shared/lib/format";
import type { Mode } from "@/shared/live/state";
import { type Clock, PERIOD_TEXT, money, openText } from "@/shared/trading/history";
import type { HistoryFilters } from "./filters";

const operations = (count: number): string => (count === 1 ? "1 operación" : `${count} operaciones`);
const totalOf = (rows: readonly HistoryItem[]): number => rows.reduce((sum, row) => sum + row.profit, 0);

/** Sin saber aún el modo, no se dice de dónde sale. */
export function historyTitle(mode: Mode | undefined): string {
  if (mode === undefined) return "Historial de la cuenta";
  return mode === "simulado" ? "Historial de las operaciones simuladas" : "Historial de la cuenta en MetaTrader";
}

/** Las cerradas: cuántas ganaron, cuántas perdieron y el total. Null si no hay ninguna. */
export function historySummary(rows: readonly HistoryItem[], currency: string): { text: string; total: number } | null {
  const closed = rows.filter((row) => !row.open);
  if (!closed.length) return null;
  const won = closed.filter((row) => row.profit > 0).length;
  const total = totalOf(closed);
  const parts = [operations(closed.length), plural(won, "ganada"), plural(closed.length - won, "perdida"), money(total, currency)];
  return { text: parts.join(" · "), total };
}

/** ¿Acierta la probabilidad? La media al abrir frente a cuántas ganaron. */
function oddsSummary(rows: readonly HistoryItem[]): string {
  const odds = rows.flatMap((row) => (row.open || row.prob_open === null ? [] : { odds: row.prob_open, won: row.profit > 0 }));
  if (!odds.length) return "";
  const average = odds.reduce((sum, row) => sum + row.odds, 0) / odds.length;
  const won = odds.filter((row) => row.won).length / odds.length;
  return (
    `Probabilidad media al abrir: ${percent(average)}; ganaron el ${percent(won)} ` +
    `(${plural(odds.length, "cerrada")} con probabilidad). `
  );
}

const clockNote = (clock: Clock): string =>
  clock === "local" ? "Horas de Ciudad de México (hora local). " : "Horas del servidor de Vantage. ";

const RESULT_NOTES: Readonly<Record<Mode, string>> = {
  operar: "El resultado incluye comisión y swap. ",
  simulado: "El resultado es simulado, sin comisión ni swap. ",
};

/** Lo que cuenta el resultado de una operación, al pasar el ratón. */
export function resultTitle({ open }: HistoryItem, mode: Mode | undefined): string | undefined {
  if (open) return "Resultado en vivo: sigue abierta";
  if (mode === undefined) return undefined;
  return mode === "simulado" ? "Resultado simulado, sin comisión ni swap" : "Resultado con comisión y swap";
}

/** Qué se está viendo, debajo de los filtros. */
export function historyNote(
  all: HistoryResponse["rows"],
  shown: readonly HistoryItem[],
  { period, clock }: HistoryFilters,
  mode: Mode | undefined,
): string {
  if (!all.length) return "Tu cuenta aún no tiene operaciones.";
  if (!shown.length) return "Ninguna operación con estos filtros.";
  const what =
    shown.length === all.length
      ? "Todas las operaciones de la cuenta"
      : `${operations(shown.length)} de ${all.length}${PERIOD_TEXT[period]}`;
  const open = shown.filter((row) => row.open).length;
  return (
    `${what}${open ? `, incluidas ${openText(open)}` : ""}. ${oddsSummary(shown)}${clockNote(clock)}` +
    `${mode ? RESULT_NOTES[mode] : ""}Se actualiza cada 10 s. Haz clic en una operación para verla en la gráfica.`
  );
}

const ODDS_BASIS: Readonly<Record<NonNullable<HistoryItem["prob_basis"]>, string>> = {
  estrategia: "según lo que acertó su estrategia en el historial",
  telegram: "según lo que acertaron las señales de Telegram",
  distancias: "solo por la distancia al SL y al TP",
};

export function oddsTitle(row: HistoryItem): string {
  const lines = [];
  if (row.prob_open !== null) {
    const basis = row.prob_basis ? ODDS_BASIS[row.prob_basis] : "";
    lines.push(`Al abrir: ${percent(row.prob_open)} de llegar a TP1 antes que al SL, ${basis}.`);
  }
  if (row.open && row.prob_live !== null) {
    const target = row.prob_target ? `TP${row.prob_target}` : "TP";
    lines.push(`Ahora: ${percent(row.prob_live)} de llegar a ${target} antes que al SL.`);
  }
  return lines.join("\n") || "Sin probabilidad: se abrió sin SL o TP, o antes de que se apuntara";
}

/** Quién la abrió, con más detalle: la estrategia o el canal y, si fue otro programa, sus señas. */
export function openedDetail(row: HistoryItem): string | null {
  if (row.detail) return row.detail;
  if (row.opened_by !== "program") return null;
  return `magic ${row.magic}${row.comment ? ` · ${row.comment}` : ""}`;
}

/** `digits`: los decimales del símbolo; sin saberlos, los que traiga el precio, hasta cinco. */
export const priceText = (value: number, digits: number | undefined): string =>
  digits === undefined ? String(Number(value.toFixed(5))) : value.toFixed(digits);

/** 0 es que no hay. */
export const priceOrDash = (value: number | null, digits: number | undefined): string =>
  value ? priceText(value, digits) : "—";
