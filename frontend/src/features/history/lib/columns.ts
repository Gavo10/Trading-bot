import { STORAGE_KEYS, readChoices } from "@/shared/lib/storage";

/** En el orden de la tabla. */
export const COLUMNS = [
  { key: "open", label: "Apertura" },
  { key: "symbol", label: "Símbolo" },
  { key: "side", label: "Tipo" },
  { key: "volume", label: "Lotes", isNumber: true },
  { key: "entry", label: "Entrada", isNumber: true },
  { key: "sl", label: "SL", isNumber: true },
  { key: "tp", label: "TP", isNumber: true },
  { key: "close", label: "Cierre" },
  { key: "exit", label: "Precio cierre", isNumber: true },
  { key: "profit", label: "Resultado", isNumber: true },
  {
    key: "prob",
    label: "Prob.",
    isNumber: true,
    title: "Probabilidad de éxito al abrir (llegar a TP1 antes que al SL); en las abiertas, también la de ahora",
  },
  { key: "opened", label: "Abierta por" },
  { key: "closed", label: "Cerrada por" },
] as const satisfies readonly { key: string; label: string; isNumber?: boolean; title?: string }[];

export type ColumnKey = (typeof COLUMNS)[number]["key"];
const KEYS = COLUMNS.map((column) => column.key);

export const savedHiddenColumns = (): ReadonlySet<ColumnKey> => readChoices(STORAGE_KEYS.historyColumns, KEYS, []);

/** Siempre queda una, sin contar «Símbolo», que solo sale con varios instrumentos. */
export function isLastShown(key: ColumnKey, hidden: ReadonlySet<ColumnKey>): boolean {
  const shown = KEYS.filter((other) => other !== "symbol" && !hidden.has(other));
  return shown.length === 1 && shown[0] === key;
}

export function toggleColumn(hidden: ReadonlySet<ColumnKey>, key: ColumnKey): ReadonlySet<ColumnKey> {
  if (hidden.has(key)) return new Set([...hidden].filter((other) => other !== key));
  return isLastShown(key, hidden) ? hidden : new Set([...hidden, key]);
}
