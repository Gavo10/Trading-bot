import { useLive } from "@/shared/live/LiveProvider";
import { digitsOf } from "@/shared/live/state";
import { useStore } from "@/shared/lib/store";
import { ZONE_LABELS } from "@/shared/trading/names";
import type { PriceChart } from "../engine/PriceChart";

const MAX_ZONES = 2;

export function ChartLegend({ chart }: { chart: PriceChart }) {
  const { bar, zones } = useStore(chart.legend, (legend) => legend);
  const symbol = useLive((state) => state.instrument?.symbol ?? "");
  const timeframe = useLive((state) => state.timeframe);
  const digits = useLive(digitsOf);
  const change = bar ? bar.close - bar.open : 0;
  return (
    <div className="legend">
      <strong>{[symbol, timeframe].filter(Boolean).join(" · ")}</strong>
      {zones.slice(0, MAX_ZONES).map((zone) => (
        <span key={zone.id} className="legend-zone" data-kind={zone.kind}>
          {ZONE_LABELS[zone.kind]} {zone.tf} {zone.side === "long" ? "alcista" : "bajista"}{" "}
          <b>
            {zone.bottom.toFixed(digits)} – {zone.top.toFixed(digits)}
          </b>
        </span>
      ))}
      {bar && (
        <>
          <span>
            O <b>{bar.open.toFixed(digits)}</b>
          </span>
          <span>
            H <b>{bar.high.toFixed(digits)}</b>
          </span>
          <span>
            L <b>{bar.low.toFixed(digits)}</b>
          </span>
          <span>
            C <b>{bar.close.toFixed(digits)}</b>
          </span>
          <span>
            Δ{" "}
            <b>
              {change >= 0 ? "+" : ""}
              {change.toFixed(digits)}
            </b>
          </span>
        </>
      )}
    </div>
  );
}
