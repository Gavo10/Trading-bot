import type { HistoryItem, HistoryResponse } from "../api/contract";
import { request } from "../api/client";
import { localTime, plural, serverMoment, signedAmount } from "../lib/format";
import { STORAGE_KEYS, readFields } from "../lib/storage";
import { AGENT_NAMES, PATTERN_SETUPS, ZONE_SETUPS } from "./names";

/** El historial de la cuenta, que comparten «Historial» y «Análisis». */
export const HISTORY_REFRESH_MS = 10_000;
export const loadHistory = (): Promise<HistoryResponse> => request("GET /api/history", { path: {}, query: {} });

// ---------- De quién es cada operación ----------

/**
 * «Pullback · RSI · Ruptura» no abre nada por sí mismo: sus operaciones son las de sus tres estrategias, las abriera el
 * usuario desde la aplicación o «Ejecutar solas». Las de «Order Blocks + FVG» son las que abrió él y las de sus zonas
 * que abrió «Ejecutar solas».
 */
export const isPatternsTrade = (row: HistoryItem): boolean =>
  PATTERN_SETUPS.includes(row.strategy ?? "") && (row.opened_by === "app" || row.opened_by === "auto");
export const isZonesTrade = (row: HistoryItem): boolean =>
  row.opened_by === "zones" || (row.opened_by === "auto" && ZONE_SETUPS.includes(row.strategy ?? ""));

const MANUAL = {
  mobile: "Manual · celular",
  desktop: "Manual · MetaTrader escritorio",
  web: "Manual · web",
  program: "Otro programa",
};
const OPENED_BY: Readonly<Record<string, string>> = { ...AGENT_NAMES, app: "Aplicación", ...MANUAL };
const CLOSED_BY: Readonly<Record<string, string>> = {
  tp: "TP alcanzado",
  sl: "SL alcanzado",
  stopout: "Stop out (margen)",
  app: "Aplicación (Cerrar)",
  telegram: AGENT_NAMES.telegram,
  ...MANUAL,
};
export const openedByLabel = (origin: string): string => OPENED_BY[origin] ?? origin;
export const closedByLabel = (origin: string | null): string => (origin === null ? "—" : (CLOSED_BY[origin] ?? origin));

// ---------- Periodo ----------

export const PERIODS = ["day", "week", "all"] as const;
export type Period = (typeof PERIODS)[number];
export const isPeriod = (value: unknown): value is Period => PERIODS.some((known) => known === value);
export const PERIOD_TEXT: Readonly<Record<Period, string>> = {
  day: " de las últimas 24 horas",
  week: " de los últimos 7 días",
  all: "",
};
const PERIOD_SECONDS: Readonly<Record<Period, number>> = { day: 86_400, week: 7 * 86_400, all: Infinity };

/** `now`: la hora del servidor, como las de las operaciones. */
export const closedWithin = (row: HistoryItem, period: Period, now: number): boolean =>
  period === "all" || (row.close_time ?? 0) >= now - PERIOD_SECONDS[period];

// ---------- Horas ----------

/** La del servidor del broker o la de Ciudad de México. */
export type Clock = "server" | "local";
export const LOCAL_TIME_ZONE = "America/Mexico_City";

const localParts = { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", timeZone: LOCAL_TIME_ZONE } as const;
const localFormats = {
  moment: new Intl.DateTimeFormat("es", localParts),
  momentWithYear: new Intl.DateTimeFormat("es", { ...localParts, year: "numeric" }),
  year: new Intl.DateTimeFormat("es", { year: "numeric", timeZone: LOCAL_TIME_ZONE }),
};

function localMoment(utcSeconds: number): string {
  const date = new Date(utcSeconds * 1000);
  const isThisYear = localFormats.year.format(date) === localFormats.year.format(new Date());
  return (isThisYear ? localFormats.moment : localFormats.momentWithYear).format(date);
}

/** Una apertura o un cierre en la hora elegida. Sin la hora real, la del servidor. */
export function momentText(clock: Clock, server: number | null, utc: number | null): string {
  if (!server) return "—";
  return clock === "local" && utc ? localMoment(utc) : serverMoment(server);
}

/** La hora elegida en «Historial», que también usa «Análisis». */
export const savedClock = (): Clock => (readFields(STORAGE_KEYS.historyFilters).clock === "local" ? "local" : "server");

// ---------- Cifras ----------

export const money = (value: number, currency: string): string => `${signedAmount(value)} ${currency}`;

/** «3 abiertas» */
export const openText = (count: number): string => plural(count, "abierta");

/** Las opciones de un filtro, por orden alfabético. */
export const sortedOptions = (options: Iterable<readonly [string, string]>): Map<string, string> =>
  new Map([...new Map(options)].toSorted((a, b) => a[1].localeCompare(b[1], "es")));

/** Falló la última petición: por qué y de cuándo es lo que se ve. */
export const staleText = (error: string, at: number | null): string =>
  at === null ? error : `${error} Lo que se ve es de las ${localTime(at)}.`;
