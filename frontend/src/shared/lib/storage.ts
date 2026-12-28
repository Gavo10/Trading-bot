/** Preferencias del navegador. Sin almacenamiento, duran lo que la página. */
export const STORAGE_KEYS = {
  timeframe: "dashboard.timeframe",
  symbol: "dashboard.symbol",
  dailyView: "dashboard.dailyView",
  dailyMode: "dashboard.dailyMode",
  zoneKinds: "dashboard.zoneKinds",
  watch: "dashboard.watch",
  levels: "dashboard.levels",
  boxes: "dashboard.boxes",
  view: "dashboard.view",
  historyFilters: "dashboard.historyFilters",
  historyColumns: "dashboard.historyColumns",
  analysis: "dashboard.analysis",
  lesson: "dashboard.lesson",
} as const;

export function readText(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

export function writeText(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // La preferencia solo vale esta vez.
  }
}

export function readJson(key: string): unknown {
  try {
    return JSON.parse(readText(key) ?? "null");
  } catch {
    return null;
  }
}

/** Los campos de un objeto guardado, o ninguno. */
export function readFields(key: string): Readonly<Record<string, unknown>> {
  const saved = readJson(key);
  return typeof saved === "object" && saved !== null ? { ...saved } : {};
}

/** Los valores guardados que siguen existiendo, o `fallback` si no hay nada válido. */
export function readChoices<T extends string>(key: string, valid: readonly T[], fallback: readonly T[]): ReadonlySet<T> {
  const saved = readJson(key);
  return new Set(Array.isArray(saved) ? valid.filter((choice) => saved.includes(choice)) : fallback);
}
