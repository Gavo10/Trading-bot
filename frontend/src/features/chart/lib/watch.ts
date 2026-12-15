import type { WatchItem } from "@/shared/api/contract";
import { andList } from "@/shared/lib/format";

export interface WatchRow {
  side: "long" | "short";
  name: string;
  text: string;
  title: string;
  isWaiting: boolean;
}

const SIDE_WORD = { long: "Compras", short: "Ventas" } as const;

/** Lo que espera cada patrón en una temporalidad («*»: en todas). */
export const watchedIn = (items: readonly WatchItem[], timeframe: string): WatchItem[] =>
  items.filter((item) => item.tf === timeframe || item.tf === "*");

/**
 * Una fila por patrón que espera, y una por motivo con los que no («Pullback y Ruptura no: H4 alcista»). Si no espera
 * ninguno y el motivo es el mismo, «Ventas no: H4 alcista».
 */
export function watchRows(items: readonly WatchItem[]): WatchRow[] {
  return (["long", "short"] as const).flatMap((side) => {
    const mine = items.filter((item) => item.side === side);
    const waiting = mine.filter((item) => item.wait);
    const byReason = Map.groupBy(
      mine.filter((item) => !item.wait),
      (item) => item.short,
    );
    return [
      ...waiting.map((item) => ({ side, name: item.name, text: item.short, title: item.text, isWaiting: true })),
      ...[...byReason].map(([reason, group]) => ({
        side,
        name: !waiting.length && byReason.size === 1 ? SIDE_WORD[side] : andList(group.map((item) => item.name)),
        text: `no: ${reason}`,
        title: group.map((item) => `${item.name}: ${item.text}`).join("\n"),
        isWaiting: false,
      })),
    ];
  });
}
