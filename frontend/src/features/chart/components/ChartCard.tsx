import { useEffect, useRef } from "react";
import { useStore } from "@/shared/lib/store";
import type { MoveLevel } from "@/shared/trading/trades";
import type { PriceChart } from "../engine/PriceChart";
import { useChartLayers } from "../hooks/useChartLayers";
import { useLayerToggles } from "../hooks/useLayerToggles";
import { useOverlayPlacement } from "../hooks/useOverlayPlacement";
import { usePriceChart } from "../hooks/usePriceChart";
import { ChartLegend } from "./ChartLegend";
import { ChartStatus } from "./ChartStatus";
import { ChartTools } from "./ChartTools";
import { LevelConfirm } from "./LevelConfirm";
import { WatchPanel } from "./WatchPanel";
import "@/shared/chart/overlays.css";
import "./chart.css";

/** `selectedTrade`: la única operación que se dibuja; null, todas. `onMoveLevel`: envía el SL o el TP arrastrado, al confirmarlo. */
export function ChartCard({ selectedTrade, onMoveLevel }: { selectedTrade: string | null; onMoveLevel: MoveLevel }) {
  const card = useRef<HTMLElement>(null);
  const container = useRef<HTMLDivElement>(null);
  const overlay = useRef<HTMLDivElement>(null);
  const status = useRef<HTMLDivElement>(null);
  const tools = useRef<HTMLDivElement>(null);
  const toggles = useLayerToggles();
  const chart = usePriceChart(container, overlay);
  useChartLayers(chart, toggles, selectedTrade);
  useOverlayPlacement(chart, { card, overlay, status, tools });
  useEffect(() => {
    chart?.setLevelMover(onMoveLevel);
    return () => chart?.setLevelMover(null);
  }, [chart, onMoveLevel]);

  return (
    <section className="card chart-card" aria-label="Gráfica de precio" ref={card}>
      <div className="chart-overlay" ref={overlay}>
        {chart && <ChartLegend chart={chart} />}
        {toggles.isWatchShown && <WatchPanel />}
      </div>
      <ChartStatus ref={status} />
      <div className="chart" ref={container} />
      {chart && <ChartNote chart={chart} />}
      {chart && <LevelConfirm chart={chart} />}
      <ChartTools ref={tools} toggles={toggles} onCenter={() => chart?.center()} />
    </section>
  );
}

function ChartNote({ chart }: { chart: PriceChart }) {
  const note = useStore(chart.note, (text) => text);
  return (
    <div className="chart-note" role="status" hidden={!note}>
      {note}
    </div>
  );
}
