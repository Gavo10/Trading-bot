import type { Day } from "@/shared/api/contract";
import { signedAmount } from "@/shared/lib/format";
import { type Month, intensity, outsideDays, shortAmount } from "../lib/month";

const WEEKDAYS = ["LUN", "MAR", "MIÉ", "JUE", "VIE", "SÁB", "DOM"];
const longDay = new Intl.DateTimeFormat("es", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });

interface Props {
  month: Month;
  days: readonly Day[];
  currency: string;
  today: string;
}

/** Un mes de lunes a domingo: verde lo que ganó y rojo lo que perdió, más intenso cuanto más. */
export function DailyCalendar({ month, days, currency, today }: Props) {
  const { before, after } = outsideDays(month, days.length);
  const weeks = (before.length + days.length + after.length) / 7;
  return (
    <div className="daily-calendar" role="grid" aria-label="Resultado de cada día del mes" style={{ gridTemplateRows: `auto repeat(${weeks}, minmax(0, 1fr))` }}>
      {WEEKDAYS.map((day) => (
        <span key={day} className="weekday" role="columnheader">
          {day}
        </span>
      ))}
      {before.map((number) => (
        <span key={`before-${number}`} className="day-cell outside">
          <span className="day-number">{number}</span>
        </span>
      ))}
      {days.map((day) => (
        <DayCell key={day.date} day={day} currency={currency} today={today} strength={intensity(day.profit, days)} />
      ))}
      {after.map((number) => (
        <span key={`after-${number}`} className="day-cell outside">
          <span className="day-number">{number}</span>
        </span>
      ))}
    </div>
  );
}

function DayCell({ day, currency, today, strength }: { day: Day; currency: string; today: string; strength: number }) {
  const { date, profit, trades } = day;
  const hasResult = trades > 0 || profit !== 0;
  const tone = profit > 0 ? "gain" : profit < 0 ? "loss" : "";
  const closed = trades === 1 ? "1 operación cerrada" : `${trades} operaciones cerradas`;
  const detail = hasResult ? `${signedAmount(profit)} ${currency} · ${closed}` : date > today ? "aún no ha llegado" : "sin operaciones";
  const classes = ["day-cell", tone, date === today && "today", date > today && "future"].filter(Boolean).join(" ");
  return (
    <div
      role="gridcell"
      className={classes}
      style={tone ? ({ "--share": `${Math.round(10 + 30 * strength)}%` } as React.CSSProperties) : undefined}
      title={`${longDay.format(new Date(`${date}T00:00:00Z`))}: ${detail}`}
    >
      <span className="day-number">{Number(date.slice(8))}</span>
      {hasResult && <span className="day-amount">{shortAmount(profit)}</span>}
    </div>
  );
}
