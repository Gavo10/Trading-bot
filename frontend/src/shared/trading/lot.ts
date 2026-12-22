import type { LotResponse } from "../api/contract";

/** Con los decimales del paso del broker: 0.3 -> «0.30» si el paso es 0.01. */
export function formatLot({ lot, step }: Pick<LotResponse, "lot" | "step">): string {
  const decimals = String(step).split(".")[1]?.length ?? 0;
  return lot.toFixed(decimals);
}
