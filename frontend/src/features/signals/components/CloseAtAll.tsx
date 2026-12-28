import { useState } from "react";
import { request } from "@/shared/api/client";
import { useConnection, useLive } from "@/shared/live/LiveProvider";
import { useTradeActions } from "../hooks/useOrderDesk";
import { OrderNotices } from "./OrderNotices";

const TARGETS = [1, 2, 3] as const;

/** Todas las operaciones del símbolo, también las de Telegram, se cierran enteras en un TP: las abiertas y las que se abran. */
export function CloseAtAll({ symbol }: { symbol: string }) {
  const { store } = useConnection();
  const choices = useLive((state) => state.closeAtAll);
  const current = choices?.[symbol] ?? null;
  const actions = useTradeActions(`close-at-all:${symbol}`, () => String(current));
  const [failures, setFailures] = useState<readonly string[]>([]);
  const label = `Cerrar las de ${symbol} en`;

  const choose = async (tp: number | null) => {
    setFailures([]);
    const send = () => request("PUT /api/close-at-all", { path: {}, query: { symbol }, body: { tp } });
    const response = await actions.send("close-at", send);
    if (!response) return;
    store.set({ ...store.get(), closeAtAll: response.close_at_all });
    setFailures(response.errors);
  };

  return (
    <>
      <div className="close-at close-at-all">
        <span>{label}</span>
        <fieldset className="segmented" aria-label={label}>
          {TARGETS.map((number) => {
            const isChosen = current === number;
            return (
              <button
                key={number}
                type="button"
                aria-pressed={isChosen}
                disabled={choices === null || !actions.canSend("close-at")}
                title={
                  isChosen
                    ? `Elegido: las operaciones de ${symbol}, también las de Telegram, se cierran enteras en TP${number}. Clic para ` +
                      "apagarlo (vuelven a cerrarse en el último TP)"
                    : `Cerrar enteras en TP${number} todas las operaciones de ${symbol}, también las de Telegram: ` +
                      "las abiertas y las que se abran"
                }
                onClick={() => void choose(isChosen ? null : number)}
              >
                TP{number}
              </button>
            );
          })}
        </fieldset>
      </div>
      {failures.length > 0 && (
        <p className="signal-error" role="alert">
          No se pudo cambiar el TP de: {failures.join("; ")}
        </p>
      )}
      <OrderNotices actions={actions} />
    </>
  );
}
