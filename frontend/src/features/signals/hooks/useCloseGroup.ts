import { useEffect, useState } from "react";
import { request } from "@/shared/api/client";
import { useConnection } from "@/shared/live/LiveProvider";
import { applyResponse } from "@/shared/live/state";
import { type CloseGroup, closeSummary } from "../lib/closeGroup";
import { useTradeActions } from "./useOrderDesk";

const RESULT_MS = 12_000;

/** Cierra un grupo de operaciones del símbolo. `result`: qué pasó; si no hubo fallos, se quita solo. */
export function useCloseGroup(symbol: string) {
  const { store } = useConnection();
  const actions = useTradeActions(`close-trades:${symbol}`, () => "");
  const [closing, setClosing] = useState<CloseGroup | null>(null);
  const [result, setResult] = useState<{ text: string; isError: boolean } | null>(null);

  useEffect(() => {
    if (!result || result.isError) return undefined;
    const timer = setTimeout(() => setResult(null), RESULT_MS);
    return () => clearTimeout(timer);
  }, [result]);

  const close = async (which: CloseGroup) => {
    setClosing(which);
    setResult(null);
    const send = () => request("POST /api/close-trades", { path: {}, query: { symbol }, body: { which } });
    const response = await actions.send("close", send);
    setClosing(null);
    if (!response) return;
    store.set(applyResponse(store.get(), symbol, response));
    setResult({ text: closeSummary(response, which, symbol), isError: response.errors.length > 0 });
  };
  return { actions, close, closing: actions.isBusy ? closing : null, result };
}
