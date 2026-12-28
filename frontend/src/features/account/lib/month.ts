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

/** Todos los días del mes, sin operaciones: lo que se ve mientras llegan las cifras. */
export function emptyDays({ year, month }: Month): { date: string; profit: number; trades: number }[] {
  const count = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const prefix = `${year}-${String(month).padStart(2, "0")}`;
  return Array.from({ length: count }, (_, k) => ({ date: `${prefix}-${String(k + 1).padStart(2, "0")}`, profit: 0, trades: 0 }));
}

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

/** «+96», «−8,4», «+1,1K»: corto, para que quepa en la casilla del día. */
export function shortAmount(value: number): string {
  const sign = { signDisplay: "exceptZero" } as const;
  if (Math.abs(value) >= 1000) return `${new Intl.NumberFormat(undefined, { ...sign, maximumFractionDigits: 1 }).format(value / 1000)}K`;
  const digits = Math.abs(value) >= 100 ? 0 : 1;
  return new Intl.NumberFormat(undefined, { ...sign, maximumFractionDigits: digits }).format(value);
}

/** Días del mes anterior que llenan la primera semana y del siguiente que llenan la última. */
export function outsideDays(month: Month, count: number): { before: number[]; after: number[] } {
  const blanks = leadingBlanks(month);
  const lastBefore = new Date(Date.UTC(month.year, month.month - 1, 0)).getUTCDate();
  const before = Array.from({ length: blanks }, (_, k) => lastBefore - blanks + 1 + k);
  const after = Array.from({ length: (7 - ((blanks + count) % 7)) % 7 }, (_, k) => k + 1);
  return { before, after };
}
