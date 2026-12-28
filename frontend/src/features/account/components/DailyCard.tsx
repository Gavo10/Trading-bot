import { useState } from "react";
import { signClass, signedAmount } from "@/shared/lib/format";
import { STORAGE_KEYS, readText, writeText } from "@/shared/lib/storage";
import { useLive } from "@/shared/live/LiveProvider";
import { RefreshButton } from "@/shared/ui/RefreshButton";
import { useMonthDaily } from "../hooks/useMonthDaily";
import { DAILY_VIEWS, type DailyView, VIEW_LABELS, VIEW_SOURCES } from "../lib/dailyViews";
import { type Month, monthOf, monthTitle, sameMonth, shiftMonth } from "../lib/month";
import { DailyCalendar } from "./DailyCalendar";
import { DailyLine } from "./DailyLine";
import "./daily.css";

const MODES = ["calendar", "line"] as const;
type Mode = (typeof MODES)[number];
const MODE_LABELS: Readonly<Record<Mode, string>> = { calendar: "Calendario", line: "Líneas" };

function saved<T extends string>(key: string, options: readonly T[], fallback: T): T {
  const value = readText(key);
  return options.find((option) => option === value) ?? fallback;
}

/** Hoy en el servidor: el último día que manda el resultado de la semana; si aún no llegó, el del navegador. */
function useToday(): string {
  const last = useLive((state) => state.daily?.all.days.at(-1)?.date ?? null);
  const [browser] = useState(() => new Date().toISOString().slice(0, 10));
  return last ?? browser;
}

/** Resultado de cada día de un mes, en calendario o en líneas, con flechas para ir a otros meses. */
export function DailyCard() {
  const today = useToday();
  const current = monthOf(today);
  const [picked, setPicked] = useState<Month | null>(null);
  const month = picked ?? current;
  const isCurrent = sameMonth(month, current);
  const [view, setView] = useState(() => saved(STORAGE_KEYS.dailyView, DAILY_VIEWS, "all"));
  const [mode, setMode] = useState(() => saved(STORAGE_KEYS.dailyMode, MODES, "calendar"));
  const { daily, error, isLoading, reload } = useMonthDaily(month, isCurrent);
  const group = daily?.[view];
  const total = group?.days.reduce((sum, day) => sum + day.profit, 0) ?? 0;

  const go = (offset: number) => {
    const next = shiftMonth(month, offset);
    setPicked(sameMonth(next, current) ? null : next);
  };
  const chooseMode = (next: Mode) => {
    writeText(STORAGE_KEYS.dailyMode, next);
    setMode(next);
  };
  const chooseView = (next: DailyView) => {
    writeText(STORAGE_KEYS.dailyView, next);
    setView(next);
  };

  return (
    <section className="card daily-card" aria-labelledby="daily-title">
      <div className="card-head">
        <h2 id="daily-title">Resultados</h2>
        <Segmented label="Cómo verlo" options={MODES} labels={MODE_LABELS} value={mode} onChange={chooseMode} />
        <RefreshButton label="Actualizar resultados" isLoading={isLoading} onClick={reload} />
      </div>
      <div className="month-bar">
        <button type="button" className="month-arrow" aria-label="Mes anterior" onClick={() => go(-1)}>
          ‹
        </button>
        <span className="month-title">{monthTitle(month)}</span>
        <button type="button" className="month-arrow" aria-label="Mes siguiente" disabled={isCurrent} onClick={() => go(1)}>
          ›
        </button>
        <select className="daily-view" aria-label="Qué trades incluir" title={VIEW_SOURCES[view]} value={view} onChange={(event) => chooseView(event.target.value as DailyView)}>
          {DAILY_VIEWS.map((option) => (
            <option key={option} value={option}>
              {VIEW_LABELS[option]}
            </option>
          ))}
        </select>
        <span className={`week-total ${signClass(total)}`}>{group && `${signedAmount(total)} ${group.currency}`}</span>
      </div>
      {group ? (
        mode === "calendar" ? (
          <DailyCalendar month={month} days={group.days} currency={group.currency} today={today} />
        ) : (
          <DailyLine days={group.days} currency={group.currency} today={today} />
        )
      ) : (
        <div className="daily-empty">{error ? "Sin datos" : "Cargando…"}</div>
      )}
      {error !== null && (
        <p className="kpi-sub warn" role="status">
          {error}
        </p>
      )}
    </section>
  );
}

interface SegmentedProps<T extends string> {
  label: string;
  options: readonly T[];
  labels: Readonly<Record<T, string>>;
  value: T;
  onChange: (value: T) => void;
}

function Segmented<T extends string>({ label, options, labels, value, onChange }: SegmentedProps<T>) {
  return (
    <fieldset className="segmented" aria-label={label}>
      {options.map((option) => (
        <button key={option} type="button" aria-pressed={option === value} onClick={() => onChange(option)}>
          {labels[option]}
        </button>
      ))}
    </fieldset>
  );
}
