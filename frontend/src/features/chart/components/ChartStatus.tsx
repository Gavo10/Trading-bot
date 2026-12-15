import type { Ref } from "react";
import { useLive } from "@/shared/live/LiveProvider";
import { connectionStatus } from "@/shared/live/state";
import { clockText } from "@/shared/lib/format";
import { useNow } from "@/shared/lib/useNow";
import { timeframeSeconds } from "@/shared/trading/timeframes";
import { secondsToClose } from "../lib/countdown";

/** Arriba a la derecha de la gráfica: la tendencia y cuánto falta para que cierre la vela. */
export function ChartStatus({ ref }: { ref: Ref<HTMLDivElement> }) {
  return (
    <div className="chart-status" ref={ref}>
      <ChartTrend />
      <Countdown />
    </div>
  );
}

function trendLook(direction: number): { dir: string; arrow: string; label: string } {
  if (direction > 0) return { dir: "up", arrow: "▲", label: "Alcista" };
  if (direction < 0) return { dir: "down", arrow: "▼", label: "Bajista" };
  return { dir: "flat", arrow: "↔", label: "Sin tendencia" };
}

function ChartTrend() {
  const timeframe = useLive((state) => state.timeframe);
  const watch = useLive((state) => state.watch);
  const trend = watch?.trends[timeframe];
  if (!trend) {
    const title = watch
      ? `Aún no hay velas suficientes de ${timeframe} para la tendencia (EMA20 y EMA50).`
      : `La tendencia de ${timeframe} se ve al cerrar la próxima vela.`;
    return (
      <div className="chart-trend" data-dir="" title={title}>
        Tendencia de {timeframe}…
      </div>
    );
  }
  const { dir, arrow, label } = trendLook(trend.dir);
  return (
    <div className="chart-trend" data-dir={dir} title={trend.text}>
      <span className="chart-trend-arrow" aria-hidden="true">
        {arrow}
      </span>
      {label} en {timeframe}
    </div>
  );
}

function Countdown() {
  const now = useNow(1000);
  const timeframe = useLive((state) => state.timeframe);
  const utcOffset = useLive((state) => state.instrument?.utc_offset ?? null);
  const hasPrices = useLive((state) => ["live", "connecting"].includes(connectionStatus(state, now)));
  if (!hasPrices || utcOffset === null) {
    return (
      <div
        className="chart-countdown"
        title={
          "Sin precios o sin movimiento en el último minuto (¿mercado cerrado?): la vela cierra con el primer precio " +
          "que llegue después de su hora."
        }
      >
        Vela: <b>sin precios</b>
      </div>
    );
  }
  const left = clockText(secondsToClose(now, timeframeSeconds(timeframe), utcOffset));
  return (
    <div
      className="chart-countdown"
      title={`La vela de ${timeframe} cierra en ${left} (con el reloj de esta computadora).`}
    >
      Cierra en <b>{left}</b>
    </div>
  );
}
