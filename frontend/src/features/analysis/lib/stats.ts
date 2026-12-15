import type { HistoryItem } from "@/shared/api/contract";

/**
 * Cerró en 0.00, casi siempre porque tocó TP1, el SL pasó a la entrada y el precio volvió. Ni ganó ni perdió: se cuenta
 * aparte.
 */
const isEven = (row: HistoryItem): boolean => Math.abs(row.profit) < 0.005;
const isWon = (row: HistoryItem): boolean => row.profit > 0 && !isEven(row);

export const sumProfit = (rows: readonly HistoryItem[]): number => rows.reduce((total, row) => total + row.profit, 0);
const averageOf = (rows: readonly HistoryItem[]): number | null => (rows.length ? sumProfit(rows) / rows.length : null);

export interface Stats {
  count: number;
  won: number;
  even: number;
  lost: number;
  total: number;
  winRate: number | null;
  averageWin: number | null;
  averageLoss: number | null;
  /** Las que tienen probabilidad al abrir, su media y cómo acabaron. Null si ninguna. */
  odds: { count: number; average: number; won: number; even: number } | null;
}

/** Cómo fueron unas operaciones cerradas. */
export function statsOf(rows: readonly HistoryItem[]): Stats {
  const won = rows.filter(isWon);
  const even = rows.filter(isEven);
  const lost = rows.filter((row) => row.profit < 0 && !isEven(row));
  return {
    count: rows.length,
    won: won.length,
    even: even.length,
    lost: lost.length,
    total: sumProfit(rows),
    winRate: rows.length ? won.length / rows.length : null,
    averageWin: averageOf(won),
    averageLoss: averageOf(lost),
    odds: oddsOf(rows),
  };
}

function oddsOf(rows: readonly HistoryItem[]): Stats["odds"] {
  const withOdds = rows.filter((row) => row.prob_open !== null);
  if (!withOdds.length) return null;
  return {
    count: withOdds.length,
    average: withOdds.reduce((total, row) => total + (row.prob_open ?? 0), 0) / withOdds.length,
    won: withOdds.filter(isWon).length,
    even: withOdds.filter(isEven).length,
  };
}
