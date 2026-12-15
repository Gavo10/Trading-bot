import { useMemo, useRef, useState } from "react";
import type { HistoryItem } from "@/shared/api/contract";
import { usePolling } from "@/shared/api/usePolling";
import { signClass } from "@/shared/lib/format";
import { useLive } from "@/shared/live/LiveProvider";
import { HISTORY_REFRESH_MS, loadHistory, staleText } from "@/shared/trading/history";
import { RefreshButton } from "@/shared/ui/RefreshButton";
import "@/shared/ui/filters.css";
import { useHiddenColumns } from "../hooks/useHiddenColumns";
import { useHistoryFilters } from "../hooks/useHistoryFilters";
import { filterOptions, filterRows } from "../lib/filters";
import { historyNote, historySummary, historyTitle } from "../lib/historyText";
import { HistoryFilters } from "./HistoryFilters";
import { HistoryTable } from "./HistoryTable";
import { TradePanel } from "./TradePanel";
import "./history.css";

const NARROW = "(max-width: 1100px)"; // la gráfica queda debajo de la tabla

/** Las operaciones de la cuenta y, al elegir una, su gráfica. `isActive`: la sección se ve. */
export function HistorySection({ isActive }: { isActive: boolean }) {
  const { data, at, error, isLoading, refresh } = usePolling(loadHistory, isActive, HISTORY_REFRESH_MS);
  const mode = useLive((state) => state.instrument?.mode);
  const options = useMemo(() => data && filterOptions(data), [data]);
  const { filters, change } = useHistoryFilters(options);
  const columns = useHiddenColumns();
  const [selected, setSelected] = useState<{ row: HistoryItem; timeframe: string | null } | null>(null);
  const table = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLElement>(null);

  // Si la elegida ya no está en el historial, se queda lo que se ve.
  const current = selected && data?.rows.find((row) => row.position === selected.row.position);
  if (selected && current && current !== selected.row) setSelected({ ...selected, row: current });

  const rows = useMemo(() => (data ? filterRows(data, filters) : []), [data, filters]);
  const summary = data && historySummary(rows, data.currency);

  const select = (row: HistoryItem, isClick: boolean) => {
    if (row.position !== selected?.row.position) setSelected({ row, timeframe: null });
    if (isClick && window.matchMedia(NARROW).matches) {
      requestAnimationFrame(() => panel.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
    }
  };
  const deselect = () => {
    table.current?.querySelector<HTMLElement>("tr[aria-current]")?.focus();
    setSelected(null);
  };

  return (
    <section className="history-view" aria-labelledby="history-title" hidden={!isActive}>
      <div className="card history-card">
        <div className="card-head">
          <h2 id="history-title">{historyTitle(mode)}</h2>
          <span className={`history-summary ${signClass(summary?.total ?? 0)}`}>{summary?.text}</span>
          <RefreshButton label="Actualizar historial" isLoading={isLoading} onClick={refresh} />
        </div>
        <HistoryFilters filters={filters} options={options} onChange={change} columns={columns} />
        <p className={error === null ? "kpi-sub" : "kpi-sub warn"} role="status">
          {error !== null ? staleText(error, at) : data ? historyNote(data.rows, rows, filters, mode) : "Cargando…"}
        </p>
        <div className={`history-split ${selected ? "has-trade" : ""} ${error === null ? "" : "old-rows"}`}>
          <div className="history-scroll" ref={table}>
            {data && (
              <HistoryTable
                rows={rows}
                info={data}
                clock={filters.clock}
                hidden={columns.hidden}
                selected={selected?.row.position ?? null}
                onSelect={select}
                onDeselect={deselect}
              />
            )}
          </div>
          {data && selected && (
            <TradePanel
              ref={panel}
              row={selected.row}
              info={data}
              mode={mode}
              updatedAt={at}
              clock={filters.clock}
              timeframe={selected.timeframe}
              onTimeframe={(timeframe) => setSelected({ ...selected, timeframe })}
              onClose={deselect}
            />
          )}
        </div>
      </div>
    </section>
  );
}
