import { createContext, use } from "react";
import { useLive } from "@/shared/live/LiveProvider";
import { canSendOrders } from "@/shared/live/state";
import { useStore } from "@/shared/lib/store";
import type { Notice, OrderDesk, TradeAction } from "../lib/orderDesk";

export const DeskContext = createContext<OrderDesk | null>(null);

export interface TradeActions {
  isBusy: boolean;
  /** Los avisos que siguen valiendo tal como está la operación. */
  notices: readonly Notice[];
  canSend: (action: TradeAction) => boolean;
  send: <T>(action: TradeAction, request: () => Promise<T>) => Promise<T | null>;
  acknowledge: (notice: Notice) => void;
}

/** Las peticiones sobre una operación. `stateKeyOf`: lo que tiene que cambiar para que un aviso deje de valer. */
export function useTradeActions(id: string, stateKeyOf: (action: TradeAction) => string): TradeActions {
  const desk = use(DeskContext);
  if (!desk) throw new Error("Falta DeskContext");
  const isBusy = useStore(desk.store, (state) => state.busy.has(id));
  const all = useStore(desk.store, (state) => state.notices);
  const isConnected = useLive(canSendOrders);
  return {
    isBusy,
    notices: all.filter((notice) => notice.id === id && notice.stateKey === stateKeyOf(notice.action)),
    canSend: (action) => isConnected && !isBusy && !desk.isBlocked(id, stateKeyOf(action)),
    send: (action, request) => desk.send({ id, action, stateKey: stateKeyOf(action) }, request),
    acknowledge: (notice) => desk.acknowledge(notice),
  };
}
