import { useEffect, useState } from "react";
import { ApiError, request } from "@/shared/api/client";
import { useConnection, useLive } from "@/shared/live/LiveProvider";
import { formatLot } from "@/shared/trading/lot";

const SAVED_MS = 3000;

type Hint = { text: string; kind: "saved" | "error" } | null;

/** El lotaje del símbolo que se mira. Lo escrito y sin guardar se olvida al cambiar de símbolo, no si llegan datos. */
export function useLotForm() {
  const { store } = useConnection();
  const lot = useLive((state) => state.lot);
  const symbol = useLive((state) => state.symbolKey);
  const [draft, setDraft] = useState<{ symbol: string | null; text: string } | null>(null);
  const [hint, setHint] = useState<Hint>(null);
  const [isSaving, setSaving] = useState(false);

  const saved = lot ? formatLot(lot) : "";
  const value = draft?.symbol === symbol ? draft.text : saved;
  const isDirty = lot !== null && (value === "" || Number(value) !== lot.lot);

  useEffect(() => {
    if (hint?.kind !== "saved") return undefined;
    const timer = setTimeout(() => setHint(null), SAVED_MS);
    return () => clearTimeout(timer);
  }, [hint]);

  const edit = (text: string) => {
    setDraft({ symbol, text });
    setHint(null);
  };

  const save = async () => {
    const number = Number(value);
    if (value === "" || !Number.isFinite(number)) {
      setHint({ text: "Escribe un número, p. ej. 0.10", kind: "error" });
      return;
    }
    setSaving(true);
    try {
      const response = await request("PUT /api/lot", { path: {}, query: { symbol }, body: { lot: number } });
      if (response.symbol !== store.get().symbolKey) return; // se cambió de símbolo mientras tanto
      store.set({ ...store.get(), lot: response });
      setDraft(null);
      setHint({ text: `Guardado: ${formatLot(response)} lotes`, kind: "saved" });
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      setHint({ text: error.message, kind: "error" });
    } finally {
      setSaving(false);
    }
  };

  return { lot, symbol, value, isDirty, isSaving, hint, edit, save: () => void save() };
}
