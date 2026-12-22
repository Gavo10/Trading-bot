import { request } from "@/shared/api/client";
import type { PositionItem, SignalItem, TelegramItem } from "@/shared/api/contract";
import { useConnection } from "@/shared/live/LiveProvider";
import { applyResponse } from "@/shared/live/state";
import { positionId, telegramId } from "@/shared/trading/trades";
import type { TradeAction } from "../lib/orderDesk";
import { useTradeActions } from "./useOrderDesk";

/** Incorpora al estado lo que responde el servidor, que llega antes que por `/ws`. */
function useApplyResponse() {
  const { store } = useConnection();
  return (symbol: string | null, response: Parameters<typeof applyResponse>[2] | null) => {
    if (response) store.set(applyResponse(store.get(), symbol, response));
  };
}

/** Cómo está la operación para una acción: si cambia, sus avisos dejan de valer. */
export const tradeState =
  (item: Pick<SignalItem | TelegramItem, "status" | "ticket" | "close_at">, outcome: string | null) =>
  (action: TradeAction): string =>
    [item.status, item.ticket, outcome, action === "close-at" && item.close_at].join(":");

export function useSignalActions(signal: SignalItem) {
  const actions = useTradeActions(signal.id, tradeState(signal, signal.outcome));
  const apply = useApplyResponse();
  const { id, symbol } = signal;

  const decide = async (action: Exclude<TradeAction, "close-at" | "levels">) => {
    const path = { signal_id: id, action };
    const send = () => request("POST /api/signals/{signal_id}/{action}", { path, query: { symbol } });
    apply(symbol, await actions.send(action, send));
  };
  const closeAt = async (tp: number | null) => {
    const path = { signal_id: id };
    const send = () => request("PUT /api/signals/{signal_id}/close-at", { path, query: { symbol }, body: { tp } });
    apply(symbol, await actions.send("close-at", send));
  };
  return { actions, decide, closeAt };
}

export function useTelegramActions(item: TelegramItem) {
  const actions = useTradeActions(telegramId(item), tradeState(item, null));
  const apply = useApplyResponse();
  const path = { trade_id: item.id };

  const close = async () => {
    const send = () => request("POST /api/telegram/{trade_id}/close", { path, query: {} });
    apply(null, await actions.send("close", send));
  };
  const closeAt = async (tp: number | null) => {
    const send = () => request("PUT /api/telegram/{trade_id}/close-at", { path, query: {}, body: { tp } });
    apply(null, await actions.send("close-at", send));
  };
  return { actions, close, closeAt };
}

export function usePositionActions(position: PositionItem, symbol: string | null) {
  const actions = useTradeActions(positionId(position), () => "open");
  const apply = useApplyResponse();

  const close = async () => {
    const path = { ticket: position.ticket };
    const send = () => request("POST /api/positions/{ticket}/close", { path, query: { symbol } });
    apply(symbol, await actions.send("close", send));
  };
  return { actions, close };
}
