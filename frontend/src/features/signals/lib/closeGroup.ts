import type { CloseTradesRequest, CloseTradesResponse } from "@/shared/api/contract";
import { signedAmount } from "@/shared/lib/format";
import type { LiveState } from "@/shared/live/state";
import { isOpenSignal, visibleTelegram } from "@/shared/trading/trades";

export type CloseGroup = CloseTradesRequest["which"];

export const CLOSE_GROUPS: Readonly<Record<CloseGroup, { name: string; what: string }>> = {
  all: { name: "Todas", what: "todas las operaciones" },
  profit: { name: "Rentables", what: "las operaciones rentables (van en positivo)" },
  loss: { name: "No rentables", what: "las operaciones no rentables (en negativo o en 0)" },
};

/** Cuántas operaciones cerraría cada grupo y cuánto van, con las cifras de la lista. El servidor lo vuelve a mirar. */
export function groupTotal(
  state: Pick<LiveState, "signals" | "positions" | "telegram" | "instrument" | "symbolKey">,
  which: CloseGroup,
): { count: number; profit: number } {
  const profits = [
    ...state.signals.filter(isOpenSignal).map((signal) => signal.live_pnl ?? 0),
    ...state.positions.map((position) => position.profit),
    ...visibleTelegram(state)
      .filter((item) => item.status === "open")
      .map((item) => item.live_pnl ?? 0),
  ].filter((profit) => which === "all" || profit > 0 === (which === "profit"));
  return { count: profits.length, profit: profits.reduce((sum, profit) => sum + profit, 0) };
}

export function closeSummary(result: CloseTradesResponse, which: CloseGroup, symbol: string): string {
  const { closed, gone, errors } = result;
  const parts: string[] = [];
  if (closed) {
    const what = closed === 1 ? "Se cerró 1 operación" : `Se cerraron ${closed} operaciones`;
    parts.push(`${what} de ${symbol}: ${signedAmount(result.pnl)}.`);
  } else if (!errors.length && !gone) {
    const what = which === "all" ? "operaciones abiertas" : `operaciones ${CLOSE_GROUPS[which].name.toLowerCase()}`;
    parts.push(`No había ${what} en ${symbol}.`);
  }
  if (gone) {
    parts.push(
      gone === 1
        ? "1 ya se había cerrado (tocó su SL o TP)."
        : `${gone} ya se habían cerrado (tocaron su SL o TP).`,
    );
  }
  for (const { tickets, message } of errors) {
    const names = tickets.map((ticket) => `#${ticket}`).join(", ");
    parts.push(`No se ${tickets.length === 1 ? "pudo" : "pudieron"} cerrar ${names}: ${message}`);
  }
  return parts.join(" ");
}
