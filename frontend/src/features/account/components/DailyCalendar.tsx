import type { Day } from "@/shared/api/contract";
import { signedAmount } from "@/shared/lib/format";
import { type Month, intensity, leadingBlanks, shortAmount } from "../lib/month";

const WEEKDAYS = ["L", "M", "X", "J", "V", "S", "D"];
const longDay = new Intl.DateTimeFormat("es", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });

interface Props {
  month: Month;
  days: readonly Day[];
  currency: string;
  today: string;
}

/** Un mes en una cuadrícula de lunes a domingo: verde lo que ganó, rojo lo que perdió, más intenso cuanto más. */
export function DailyCalendar({ month, days, currency, today }: Props) {
  return (
    <div className="daily-calendar" role="grid" aria-label="Resultado de cada día del mes">
      {WEEKDAYS.map((day) => (
        <span key={day} className="weekday" role="columnheader">
          {day}
        </span>
      ))}
      {Array.from({ length: leadingBlanks(month) }, (_, k) => (
        <span key={`blank-${k}`} />
      ))}
      {days.map((day) => (
        <DayCell key={day.date} day={day} currency={currency} today={today} strength={intensity(day.profit, days)} />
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
  const share = Math.round(18 + 62 * strength);  // de un 18 % a un 80 % del color
  return (
    <div
      role="gridcell"
      className={["day-cell", tone, date === today && "today", date > today && "future"].filter(Boolean).join(" ")}
      style={tone ? { "--share": `${share}%` } as React.CSSProperties : undefined}
      title={`${longDay.format(new Date(`${date}T00:00:00Z`))}: ${detail}`}
    >
      <span className="day-number">{Number(date.slice(8))}</span>
      {hasResult && <span className="day-amount">{shortAmount(profit)}</span>}
    </div>
  );
}
