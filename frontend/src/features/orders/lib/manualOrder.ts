import type { ManualOrderRequest } from "@/shared/api/contract";

type Side = ManualOrderRequest["side"];

export interface ManualDraft {
  side: Side;
  lot: string;
  sl: string;
  tp: string;
}

/** El primer problema de lo escrito, o null si se puede enviar. `price`: el último precio conocido. */
export function draftProblem({ side, lot, sl, tp }: ManualDraft, price: number | null): string | null {
  const [volume, stop, target] = [Number(lot), Number(sl), Number(tp)];
  if (!(volume > 0)) return "Escribe el lotaje.";
  if (!(stop > 0) || !(target > 0)) return "Escribe el SL y el TP en precio.";
  if (price === null) return null;  // sin precio lo comprueba el servidor
  const isLong = side === "long";
  if (isLong ? stop >= price : stop <= price) return `En una ${isLong ? "compra" : "venta"} el SL va ${isLong ? "por debajo" : "por encima"} del precio.`;
  if (isLong ? target <= price : target >= price) return `En una ${isLong ? "compra" : "venta"} el TP va ${isLong ? "por encima" : "por debajo"} del precio.`;
  return null;
}

/** «Compra de 0.02 XAUUSD · SL 2640 · TP 2680» */
export const draftSummary = ({ side, lot, sl, tp }: ManualDraft, symbol: string): string =>
  `${side === "long" ? "Compra" : "Venta"} de ${lot} ${symbol} · SL ${sl} · TP ${tp}`;
