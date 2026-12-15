import type { HistoryItem } from "@/shared/api/contract";

/** Por el porcentaje que se ve en pantalla, redondeado. `to` no entra. */
export const PROBABILITY_RANGES = [
  { key: "r0", label: "Menos de 50 %", from: 0, to: 50 },
  { key: "r50", label: "50–59 %", from: 50, to: 60 },
  { key: "r60", label: "60–69 %", from: 60, to: 70 },
  { key: "r70", label: "70–79 %", from: 70, to: 80 },
  { key: "r80", label: "80–89 %", from: 80, to: 90 },
  { key: "r90", label: "90 % o más", from: 90, to: 101 },
] as const;

export const PROBABILITY_MINIMUMS = [50, 60, 70, 80, 90].map((from) => ({ key: `min${from}`, label: `${from} % o más`, from }));
export const NO_PROBABILITY = { key: "none", label: "Sin probabilidad" } as const;

const FILTERS = new Map<string, { from: number; to?: number }>(
  [...PROBABILITY_RANGES, ...PROBABILITY_MINIMUMS].map((filter) => [filter.key, filter]),
);

export const isProbabilityFilter = (key: string): boolean => key === NO_PROBABILITY.key || FILTERS.has(key);

export function matchesProbability(row: Pick<HistoryItem, "prob_open">, filter: string): boolean {
  if (!filter) return true;
  if (row.prob_open === null) return filter === NO_PROBABILITY.key;
  const range = FILTERS.get(filter);
  if (!range) return false;
  const percentage = Math.round(row.prob_open * 100);
  return percentage >= range.from && (range.to === undefined || percentage < range.to);
}
