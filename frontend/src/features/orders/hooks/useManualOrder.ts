import { useState } from "react";
import { ApiError, request } from "@/shared/api/client";
import { useConnection, useLive } from "@/shared/live/LiveProvider";
import { applyResponse, canSendOrders } from "@/shared/live/state";
import { formatLot } from "@/shared/trading/lot";
import { type ManualDraft, draftProblem } from "../lib/manualOrder";

type Result = { text: string; kind: "done" | "error" } | null;

/** Lo escrito para abrir una operación a mano. Se envía en dos pasos: «Abrir…» y luego «Confirmar». */
export function useManualOrder() {
  const { store } = useConnection();
  const symbol = useLive((state) => state.symbolKey);
  const lot = useLive((state) => state.lot);
  const price = useLive((state) => state.lastBar?.close ?? null);
  const canSend = useLive(canSendOrders);
  const [draft, setDraft] = useState<Omit<ManualDraft, "lot"> & { lot: string | null }>({ side: "long", lot: null, sl: "", tp: "" });
  const [isConfirming, setConfirming] = useState(false);
  const [isSending, setSending] = useState(false);
  const [result, setResult] = useState<Result>(null);
  const current: ManualDraft = { ...draft, lot: draft.lot ?? (lot ? formatLot(lot) : "") };
  const problem = draftProblem(current, price);

  const edit = (change: Partial<ManualDraft>) => {
    setDraft({ ...draft, ...change });
    setConfirming(false);
    setResult(null);
  };

  const send = async () => {
    setSending(true);
    try {
      const body = { side: current.side, lot: Number(current.lot), sl: Number(current.sl), tp: Number(current.tp) };
      const response = await request("POST /api/positions/open", { path: {}, query: { symbol }, body });
      store.set(applyResponse(store.get(), symbol, response));
      setDraft({ ...draft, sl: "", tp: "" });
      setResult({ text: `Abierta: ticket ${response.ticket}. Sale en «Posibles trades» y en la gráfica.`, kind: "done" });
    } catch (failure) {
      if (!(failure instanceof ApiError)) throw failure;
      setResult({ text: `No se abrió: ${failure.message}`, kind: "error" });
    } finally {
      setSending(false);
      setConfirming(false);
    }
  };

  return {
    symbol,
    price,
    draft: current,
    problem,
    canSend: canSend && symbol !== null && !isSending,
    isConfirming,
    isSending,
    result,
    edit,
    ask: () => setConfirming(true),
    cancel: () => setConfirming(false),
    send: () => void send(),
  };
}
