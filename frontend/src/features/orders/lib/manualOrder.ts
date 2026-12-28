import type { ManualOrderRequest } from "@/shared/api/contract";

type Side = ManualOrderRequest["side"];

export interface ManualDraft {
  side: Side;
  lot: string;
  sl: string;
  tp: string;
}

/** El precio escrito, o null si está vacío y lo pone el servidor. */
export const levelOf = (text: string): number | null => (text.trim() === "" ? null : Number(text));

/** El primer problema de lo escrito, o null si se puede enviar. `price`: el último precio conocido. */
export function draftProblem({ side, lot, sl, tp }: ManualDraft, price: number | null): string | null {
  const [stop, target] = [levelOf(sl), levelOf(tp)];
  if (!(Number(lot) > 0)) return "Guarda un lotaje en «Capital».";
  if ((stop !== null && !(stop > 0)) || (target !== null && !(target > 0))) return "El SL y el TP van en precio.";
  if (price === null) return null;  // sin precio lo comprueba el servidor
  const isLong = side === "long";
  const kind = isLong ? "compra" : "venta";
  if (stop !== null && (isLong ? stop >= price : stop <= price)) return `En una ${kind} el SL va ${isLong ? "por debajo" : "por encima"} del precio.`;
  if (target !== null && (isLong ? target <= price : target >= price)) return `En una ${kind} el TP va ${isLong ? "por encima" : "por debajo"} del precio.`;
  return null;
}
