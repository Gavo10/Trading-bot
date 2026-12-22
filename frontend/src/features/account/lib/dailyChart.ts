import type { Day } from "@/shared/api/contract";

const TOP = 16;
const BOTTOM = 34; // la etiqueta de un valor negativo y el día
const MAX_BAR_WIDTH = 40;
const MIN_BAR_HEIGHT = 2;
const CORNER = 4;

export interface DailyBar {
  day: Day;
  x: number;
  center: number;
  /** Null si el resultado es 0. */
  path: string | null;
  labelY: number;
}

/** Barra con la punta redondeada y la base recta sobre la línea del cero. */
export function barPath(x: number, width: number, base: number, tip: number): string {
  const radius = Math.min(CORNER, width / 2, Math.abs(tip - base));
  const shoulder = tip + (tip < base ? radius : -radius);
  return (
    `M${x},${base} V${shoulder} Q${x},${tip} ${x + radius},${tip} ` +
    `H${x + width - radius} Q${x + width},${tip} ${x + width},${shoulder} V${base} Z`
  );
}

/** Dónde va cada cosa en la gráfica de resultados por día. */
export function dailyLayout(days: readonly Day[], width: number, height: number) {
  const profits = days.map((day) => day.profit);
  const highest = Math.max(0, ...profits);
  const lowest = Math.min(0, ...profits);
  const [max, min] = highest === lowest ? [1, -1] : [highest, lowest];
  const y = (value: number) => TOP + ((max - value) / (max - min)) * (height - TOP - BOTTOM);
  const base = y(0);
  const band = width / days.length;
  const barWidth = Math.min(MAX_BAR_WIDTH, band * 0.5);
  const bars = days.map((day, index): DailyBar => {
    const { profit } = day;
    const exact = y(profit);
    const isTiny = Math.abs(exact - base) < MIN_BAR_HEIGHT;
    const tip = isTiny ? base - Math.sign(profit) * MIN_BAR_HEIGHT : exact;
    const center = band * (index + 0.5);
    return {
      day,
      x: band * index,
      center,
      path: profit === 0 ? null : barPath(center - barWidth / 2, barWidth, base, tip),
      labelY: profit >= 0 ? exact - 5 : exact + 13,
    };
  });
  return { base, band, bars };
}
