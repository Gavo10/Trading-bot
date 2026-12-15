import type { HistoryItem, HistoryResponse } from "@/shared/api/contract";
import { STORAGE_KEYS, readFields } from "@/shared/lib/storage";
import {
  type Clock,
  type Period,
  closedByLabel,
  closedWithin,
  isPatternsTrade,
  isPeriod,
  isZonesTrade,
  openedByLabel,
  savedClock,
  sortedOptions,
} from "@/shared/trading/history";
import { AGENT_NAMES } from "@/shared/trading/names";

/** Lo elegido encima del historial; un texto vacío no filtra. */
export interface HistoryFilters {
  period: Period;
  opened: string;
  closed: string;
  symbol: string;
  clock: Clock;
}

export type SelectFilter = "opened" | "closed" | "symbol";
export type FilterOptions = Readonly<Record<SelectFilter, ReadonlyMap<string, string>>>;

const STILL_OPEN = "open";
const text = (value: unknown): string => (typeof value === "string" ? value : "");

export function savedFilters(): HistoryFilters {
  const { period, opened, closed, symbol } = readFields(STORAGE_KEYS.historyFilters);
  return {
    period: isPeriod(period) ? period : "all",
    opened: text(opened),
    closed: text(closed),
    symbol: text(symbol),
    clock: savedClock(),
  };
}

/** Lo que hay en el historial. Los agentes salen siempre en «Abierta por», aunque aún no tengan operaciones. */
export function filterOptions({ rows, symbols }: Pick<HistoryResponse, "rows" | "symbols">): FilterOptions {
  const closed = rows.flatMap((row): [string, string][] =>
    row.open ? [[STILL_OPEN, "Sigue abierta"]] : row.closed_by ? [[row.closed_by, closedByLabel(row.closed_by)]] : [],
  );
  return {
    opened: sortedOptions([
      ...Object.entries(AGENT_NAMES),
      ...rows.map((row): [string, string] => [row.opened_by, openedByLabel(row.opened_by)]),
    ]),
    closed: sortedOptions(closed),
    symbol: sortedOptions(rows.map((row) => [row.symbol, symbols[row.symbol] ?? row.symbol])),
  };
}

/** Si lo elegido ya no está en el historial, deja de filtrar. Devuelve el mismo objeto si todo sigue valiendo. */
export function dropMissing(filters: HistoryFilters, options: FilterOptions): HistoryFilters {
  const missing = (["opened", "closed", "symbol"] as const).filter((key) => filters[key] && !options[key].has(filters[key]));
  return missing.length ? { ...filters, ...Object.fromEntries(missing.map((key) => [key, ""])) } : filters;
}

function isOpenedBy(row: HistoryItem, origin: string): boolean {
  if (origin === "patterns") return isPatternsTrade(row);
  if (origin === "zones") return isZonesTrade(row);
  return row.opened_by === origin;
}

/** El periodo es el de la hora de cierre: las abiertas salen siempre. */
export function filterRows({ rows, now }: Pick<HistoryResponse, "rows" | "now">, filters: HistoryFilters): HistoryItem[] {
  const { period, opened, closed, symbol } = filters;
  return rows.filter(
    (row) =>
      (row.open || closedWithin(row, period, now)) &&
      (!opened || isOpenedBy(row, opened)) &&
      (!closed || (closed === STILL_OPEN ? row.open : !row.open && row.closed_by === closed)) &&
      (!symbol || row.symbol === symbol),
  );
}
