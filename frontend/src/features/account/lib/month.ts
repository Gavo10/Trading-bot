import type { Day } from "@/shared/api/contract";

/** Un mes del calendario: `month` de 1 a 12. */
export interface Month {
  year: number;
  month: number;
}

export const monthOf = (iso: string): Month => ({ year: Number(iso.slice(0, 4)), month: Number(iso.slice(5, 7)) });

export const sameMonth = (a: Month, b: Month): boolean => a.year === b.year && a.month === b.month;

export function shiftMonth({ year, month }: Month, offset: number): Month {
  const index = year * 12 + month - 1 + offset;
  return { year: Math.floor(index / 12), month: (index % 12) + 1 };
}

const monthName = new Intl.DateTimeFormat("es", { month: "long", year: "numeric", timeZone: "UTC" });

/** «diciembre de 2026» */
export const monthTitle = ({ year, month }: Month): string => monthName.format(new Date(Date.UTC(year, month - 1, 1)));

/** Huecos antes del día 1 en una semana que empieza en lunes. */
export const leadingBlanks = ({ year, month }: Month): number => (new Date(Date.UTC(year, month - 1, 1)).getUTCDay() + 6) % 7;

/** Lo que pesa el resultado de un día respecto al mayor del mes, de 0 a 1. */
export function intensity(profit: number, days: readonly Day[]): number {
  const biggest = Math.max(...days.map((day) => Math.abs(day.profit)), 0);
  return biggest ? Math.abs(profit) / biggest : 0;
}

/** El resultado acumulado al cierre de cada día, hasta `today` si es de ese mes. */
export function cumulative(days: readonly Day[], today: string): { date: string; total: number; profit: number }[] {
  let total = 0;
  return days
    .filter((day) => day.date <= today)
    .map((day) => {
      total += day.profit;
      return { date: day.date, total: Math.round(total * 100) / 100, profit: day.profit };
    });
}

/** «+96», «−8,4»: corto, para que quepa en la casilla del día. */
export function shortAmount(value: number): string {
  const digits = Math.abs(value) >= 100 ? 0 : 1;
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: digits, signDisplay: "exceptZero" }).format(value);
}
