export const DAILY_VIEWS = ["all", "operated", "mobile", "telegram"] as const;
export type DailyView = (typeof DAILY_VIEWS)[number];

export const VIEW_LABELS: Readonly<Record<DailyView, string>> = {
  all: "Todas",
  operated: "Operadas",
  mobile: "Celular",
  telegram: "Telegram",
};

/** De dónde salen las cifras. */
export const VIEW_SOURCES: Readonly<Record<DailyView, string>> = {
  all: "Historial real de tu cuenta en MetaTrader 5",
  operated: "Señales aceptadas, como si se hubieran ejecutado",
  mobile: "Operaciones abiertas desde el celular, sin importar dónde se cerraron · resultado real",
  telegram: "Operaciones abiertas por el agente de Telegram, sin importar dónde se cerraron · resultado real",
};
