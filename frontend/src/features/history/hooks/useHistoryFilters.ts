import { useState } from "react";
import { STORAGE_KEYS, writeText } from "@/shared/lib/storage";
import { type FilterOptions, type HistoryFilters, dropMissing, savedFilters } from "../lib/filters";

export type ChangeFilter = <K extends keyof HistoryFilters>(key: K, value: HistoryFilters[K]) => void;

/** Los filtros elegidos, que se recuerdan. `options`: lo que hay ahora en el historial; null si aún no ha llegado. */
export function useHistoryFilters(options: FilterOptions | null): { filters: HistoryFilters; change: ChangeFilter } {
  const [chosen, setChosen] = useState(savedFilters);
  const filters = options ? dropMissing(chosen, options) : chosen;
  if (filters !== chosen) setChosen(filters);

  const change: ChangeFilter = (key, value) => {
    const next = { ...filters, [key]: value };
    writeText(STORAGE_KEYS.historyFilters, JSON.stringify(next));
    setChosen(next);
  };
  return { filters, change };
}
