import { use, useCallback } from "react";
import { request } from "@/shared/api/client";
import { useConnection } from "@/shared/live/LiveProvider";
import { type LiveState, applyResponse, canSendOrders } from "@/shared/live/state";
import { type MoveLevel, positionId, telegramId, visibleTelegram } from "@/shared/trading/trades";
import { tradeState } from "./useSignalActions";
import { DeskContext } from "./useOrderDesk";

type Levels = { sl: number | null; tp: number | null };

interface Target {
  /** El mismo que usa su tarjeta: así el aviso de un fallo sale en ella. */
  stateKey: string;
  send: (body: Levels) => Promise<Parameters<typeof applyResponse>[2]>;
}

/** La operación de la gráfica con ese identificador y cómo enviarle los niveles. Null si ya no está abierta. */
function targetOf(state: LiveState, id: string): Target | null {
  const symbol = state.symbolKey;
  const signal = state.signals.find((item) => item.id === id);
  if (signal) {
    return {
      stateKey: tradeState(signal, signal.outcome)("levels"),
      send: (body) =>
        request("PUT /api/signals/{signal_id}/levels", { path: { signal_id: id }, query: { symbol }, body }),
    };
  }
  const position = state.positions.find((item) => positionId(item) === id);
  if (position) {
    return {
      stateKey: "open",
      send: (body) =>
        request("PUT /api/positions/{ticket}/levels", { path: { ticket: position.ticket }, query: { symbol }, body }),
    };
  }
  const trade = visibleTelegram(state).find((item) => telegramId(item) === id);
  if (trade) {
    return {
      stateKey: tradeState(trade, null)("levels"),
      send: (body) => request("PUT /api/telegram/{trade_id}/levels", { path: { trade_id: trade.id }, query: {}, body }),
    };
  }
  return null;
}

/** Envía el SL o el TP soltado en la gráfica, por el mismo sitio que los botones de las tarjetas. */
export function useMoveLevel(): MoveLevel {
  const desk = use(DeskContext);
  if (!desk) throw new Error("Falta DeskContext");
  const { store } = useConnection();
  return useCallback(
    async (id, level, price) => {
      const state = store.get();
      const target = canSendOrders(state) ? targetOf(state, id) : null;
      if (!target) return false;
      const body = { sl: level === "sl" ? price : null, tp: level === "tp" ? price : null };
      const response = await desk.send({ id, action: "levels", stateKey: target.stateKey }, () => target.send(body));
      if (response) store.set(applyResponse(store.get(), state.symbolKey, response));
      return response !== null;
    },
    [desk, store],
  );
}
