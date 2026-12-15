import { useState } from "react";
import { ApiError, request } from "@/shared/api/client";
import { signClass, signedAmount } from "@/shared/lib/format";
import { STORAGE_KEYS, readText, writeText } from "@/shared/lib/storage";
import { useConnection, useLive } from "@/shared/live/LiveProvider";
import { isSimulated } from "@/shared/live/state";
import { DAILY_VIEWS, type DailyView, VIEW_LABELS, dailyNote, viewSource } from "../lib/dailyViews";
import { DailyChart } from "./DailyChart";
import "./daily.css";

function savedView(): DailyView {
  const saved = readText(STORAGE_KEYS.dailyView);
  return DAILY_VIEWS.find((view) => view === saved) ?? "all";
}

/** Resultado de los últimos 7 días. */
export function DailyCard() {
  const daily = useLive((state) => state.daily);
  const simulated = useLive(isSimulated);
  const [view, setView] = useState(savedView);
  const refresh = useDailyRefresh();
  const group = daily?.[view];
  const total = group?.days.reduce((sum, day) => sum + day.profit, 0) ?? 0;
  const note = refresh.error ?? (daily && dailyNote(daily, view, simulated));
  const isWarning = refresh.error !== null || daily?.excel.ok === false;

  const choose = (next: DailyView) => {
    writeText(STORAGE_KEYS.dailyView, next);
    setView(next);
  };

  return (
    <section className="card daily-card" aria-labelledby="daily-title">
      <div className="card-head">
        <h2 id="daily-title">Resultado por día · últimos 7 días</h2>
        <fieldset className="segmented" aria-label="Qué trades incluir">
          {DAILY_VIEWS.map((option) => (
            <button
              key={option}
              type="button"
              aria-pressed={option === view}
              title={viewSource(option, simulated)}
              onClick={() => choose(option)}
            >
              {VIEW_LABELS[option]}
            </button>
          ))}
        </fieldset>
        <span className={`week-total ${signClass(total)}`}>
          {group && `Total ${signedAmount(total)} ${group.currency}`}
        </span>
        <button
          type="button"
          className={refresh.isRefreshing ? "icon-button spinning" : "icon-button"}
          title="Actualizar ahora"
          aria-label="Actualizar resultados"
          disabled={refresh.isRefreshing}
          onClick={refresh.run}
        >
          ↻
        </button>
      </div>
      {group ? <DailyChart {...group} /> : <div className="daily-chart" />}
      <p className={isWarning ? "kpi-sub warn" : "kpi-sub"} role="status">
        {note}
      </p>
    </section>
  );
}

/** Pide que se vuelva a leer el historial. */
function useDailyRefresh() {
  const { store } = useConnection();
  const [isRefreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setRefreshing(true);
    setError(null);
    try {
      const daily = await request("POST /api/daily/refresh", { path: {}, query: {} });
      store.set({ ...store.get(), daily });
    } catch (failure) {
      if (!(failure instanceof ApiError)) throw failure;
      setError(`No se pudo actualizar: ${failure.message}`);
    } finally {
      setRefreshing(false);
    }
  };
  return { isRefreshing, error, run: () => void run() };
}
