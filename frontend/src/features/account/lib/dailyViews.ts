import type { DailyResponse } from "@/shared/api/contract";

export const DAILY_VIEWS = ["all", "operated", "mobile", "telegram"] as const;
export type DailyView = (typeof DAILY_VIEWS)[number];

export const VIEW_LABELS: Readonly<Record<DailyView, string>> = {
  all: "Todas",
  operated: "Operadas",
  mobile: "Celular",
  telegram: "Telegram",
};

/** De dónde salen las cifras. En simulado no son de la cuenta de MetaTrader ni resultados reales. */
export function viewSource(view: DailyView, isSimulated: boolean): string {
  const result = isSimulated ? "resultado simulado" : "resultado real";
  const sources: Readonly<Record<DailyView, string>> = {
    all: isSimulated ? "Historial de tu cuenta simulada" : "Historial real de tu cuenta en MetaTrader 5",
    operated: "Señales aceptadas, como si se hubieran ejecutado",
    mobile: `Operaciones abiertas desde el celular, sin importar dónde se cerraron · ${result}`,
    telegram: `Operaciones abiertas por el agente de Telegram, sin importar dónde se cerraron · ${result}`,
  };
  return sources[view];
}

/** Lo que se lee debajo de la gráfica. Si el Excel no se pudo guardar, eso va primero. */
export function dailyNote(daily: DailyResponse, view: DailyView, isSimulated: boolean): string {
  if (!daily.excel.ok) return daily.excel.message;
  const source = viewSource(view, isSimulated);
  return view === "operated" ? `${source} · ${daily.excel.message}` : source;
}
