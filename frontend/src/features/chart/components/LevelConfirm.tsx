import { useEffect } from "react";
import { useStore } from "@/shared/lib/store";
import type { PriceChart } from "../engine/PriceChart";

/** El SL o el TP soltado en la gráfica: no se envía a MetaTrader hasta pulsar Confirmar. Escape lo descarta. */
export function LevelConfirm({ chart }: { chart: PriceChart }) {
  const pending = useStore(chart.pending, (value) => value);
  useEffect(() => {
    if (!pending) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") chart.cancelLevel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [chart, pending]);
  if (!pending) return null;
  const { name, price, from, isSending } = pending;
  const text = (value: number) => value.toFixed(chart.digits);
  return (
    <div className="level-confirm" role="group" aria-label={`Nuevo ${name}`}>
      <span>
        Nuevo {name}: <b>{text(price)}</b>
        {from !== null && <span className="level-from"> (antes {text(from)})</span>}
      </span>
      <button type="button" className="primary" disabled={isSending} onClick={() => void chart.confirmLevel()}>
        {isSending ? "Enviando…" : "Confirmar"}
      </button>
      <button type="button" disabled={isSending} onClick={() => chart.cancelLevel()}>
        Cancelar
      </button>
    </div>
  );
}
