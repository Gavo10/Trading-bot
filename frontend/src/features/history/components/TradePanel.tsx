import { type Ref, useMemo, useRef } from "react";
import type { HistoryItem, HistoryResponse } from "@/shared/api/contract";
import "@/shared/chart/overlays.css";
import { signClass } from "@/shared/lib/format";
import { useStore } from "@/shared/lib/store";
import type { Mode } from "@/shared/live/state";
import { type Clock, money } from "@/shared/trading/history";
import { Segmented } from "@/shared/ui/Segmented";
import type { TradeChart } from "../engine/TradeChart";
import { useTradeBars } from "../hooks/useTradeBars";
import { useTradeChart } from "../hooks/useTradeChart";
import { priceText, resultTitle } from "../lib/historyText";
import { type TradeClock, crosshairText, tradeClock } from "../lib/tradeClock";
import { NO_BARS_TEXT, barsNote, tradeDetails, tradeSubtitle, tradeSummary } from "../lib/tradeText";
import { tradeView } from "../lib/tradeView";
import { TradeSide } from "./TradeSide";

const TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4"].map((value) => ({ value, label: value }));

interface Props {
  ref: Ref<HTMLElement>;
  row: HistoryItem;
  info: Omit<HistoryResponse, "rows">;
  mode: Mode | undefined;
  /** Cuándo llegó el historial: con cada uno se vuelven a pedir las velas de una operación abierta. */
  updatedAt: number | null;
  clock: Clock;
  timeframe: string | null;
  onTimeframe: (timeframe: string) => void;
  onClose: () => void;
}

/** Una operación en la gráfica: sus velas desde un poco antes de abrirla hasta un poco después de cerrarla. */
export function TradePanel({ ref, row, info, mode, updatedAt, clock, timeframe, onTimeframe, onClose }: Props) {
  const digits = info.digits[row.symbol];
  const name = info.symbols[row.symbol] ?? row.symbol;
  const { data, error } = useTradeBars(row, timeframe, updatedAt);
  const view = useMemo(() => tradeView(row, data, digits), [row, data, digits]);
  const times = tradeClock(clock, row);
  const context = { digits, clock, now: info.now };
  const status = error ?? (data ? (data.bars.length ? null : NO_BARS_TEXT) : "Cargando velas…");

  return (
    <section className="trade-panel" aria-labelledby="trade-title" ref={ref}>
      <div className="trade-head">
        <h3 id="trade-title">
          <TradeSide row={row} /> · {name}
        </h3>
        <span
          className={`trade-result ${signClass(row.profit)}`}
          title={resultTitle(row, mode)}
        >
          {money(row.profit, info.currency)}
        </span>
        <button
          type="button"
          className="icon-button"
          title="Cerrar la gráfica"
          aria-label="Cerrar la gráfica de la operación"
          onClick={onClose}
        >
          ×
        </button>
      </div>
      <p className="kpi-sub">{tradeSubtitle(row)}</p>
      <div className="trade-toolbar">
        <Segmented
          label="Temporalidad de la gráfica"
          options={TIMEFRAMES}
          value={data?.timeframe ?? null}
          onChange={(next) => {
            if (next !== data?.timeframe) onTimeframe(next);
          }}
        />
        <span className="kpi-sub" role="status">
          {data && barsNote(data, times.clock)}
        </span>
      </div>
      <TradeCandles
        key={row.position}
        shown={{ position: row.position, data, view, digits, clock: times }}
        name={name}
        label={tradeSummary(row, view, name, context)}
        status={status}
      />
      <dl className="trade-levels">
        {tradeDetails(row, view, context).map(({ label, value, note }) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>
              {value}
              {note && <small>{note}</small>}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

interface CandlesProps {
  shown: Parameters<typeof useTradeChart>[1];
  name: string;
  label: string;
  status: string | null;
}

function TradeCandles({ shown, name, label, status }: CandlesProps) {
  const container = useRef<HTMLDivElement>(null);
  const chart = useTradeChart(container, shown);
  const timeframe = shown.data?.timeframe;
  return (
    <div className="trade-chart-wrap">
      <div className="trade-chart" ref={container} role="img" aria-label={label} />
      {chart && timeframe && (
        <Legend chart={chart} title={`${name} · ${timeframe}`} digits={shown.digits} clock={shown.clock} />
      )}
      <div className="chart-note trade-status" role="status" hidden={status === null}>
        {status}
      </div>
    </div>
  );
}

interface LegendProps {
  chart: TradeChart;
  title: string;
  digits: number | undefined;
  clock: TradeClock;
}

function Legend({ chart, title, digits, clock }: LegendProps) {
  const bar = useStore(chart.hovered, (hovered) => hovered);
  const figures = bar && ([["O", bar.open], ["H", bar.high], ["L", bar.low], ["C", bar.close]] as const);
  return (
    <div className="legend trade-legend" aria-hidden="true">
      <strong>{title}</strong>
      {bar && <span>{crosshairText(bar.time, clock)}</span>}
      {figures?.map(([label, value]) => (
        <span key={label}>
          {label} <b>{priceText(value, digits)}</b>
        </span>
      ))}
    </div>
  );
}
