// Cifras de las lecciones. Los espacios de dentro no parten la línea.

/** «+$205», «−$110» */
export const money = (value: number, digits = 0): string =>
  `${value < 0 ? "−" : "+"}$${Math.abs(value).toFixed(digits)}`;

export const dollars = (value: number): string => `$${Math.abs(Math.round(value))}`;

/** 0.015 -> «1.5 %» */
export const exactPercent = (ratio: number): string => `${Math.round(ratio * 1000) / 10}\u00a0%`;

/** 0.966 -> «97 %» */
export const roundPercent = (ratio: number): string => `${Math.round(ratio * 100)}\u00a0%`;

/** 2000 -> «2 000» */
export const thousands = (value: number): string => String(value).replace(/\B(?=(\d{3})+(?!\d))/g, "\u00a0");

/** Lo acumulado, desde cero: tiene un valor más que `values`. */
export function cumulative(values: readonly number[]): number[] {
  const totals = [0];
  for (const value of values) totals.push((totals.at(-1) ?? 0) + value);
  return totals;
}
