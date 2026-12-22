import { useEffect } from "react";
import { useStore } from "@/shared/lib/store";
import type { PriceChart } from "../engine/PriceChart";

/**
 * El SL y el TP soltados en la gráfica: no se envían a MetaTrader hasta pulsar Confirmar, y se envían juntos.
 * Escape los descarta.
 */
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
  const { levels, isSending } = pending;
  const text = (value: number) => value.toFixed(chart.digits);
  return (
    <div className="level-confirm" role="group" aria-label={`Nuevo ${levels.map(({ name }) => name).join(" y ")}`}>
      {levels.map(({ level, name, price, from }) => (
        <span key={level}>
          Nuevo {name}: <b>{text(price)}</b>
          {from !== null && <span className="level-from"> (antes {text(from)})</span>}
        </span>
      ))}
      <button type="button" className="primary" disabled={isSending} onClick={() => void chart.confirmLevel()}>
        {isSending ? "Enviando…" : "Confirmar"}
      </button>
      <button type="button" disabled={isSending} onClick={() => chart.cancelLevel()}>
        Cancelar
      </button>
    </div>
  );
}
