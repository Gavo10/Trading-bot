import { amount } from "@/shared/lib/format";
import type { Point } from "./board";

const formats = {
  hours: new Intl.DateTimeFormat("es", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" }),
  days: new Intl.DateTimeFormat("es", { day: "numeric", month: "short", timeZone: "UTC" }),
};
const HOUR = 3600;
const DAY = 24 * HOUR;
const TIME_STEPS = [HOUR, 2 * HOUR, 3 * HOUR, 6 * HOUR, 12 * HOUR, DAY, 2 * DAY, 7 * DAY, 14 * DAY, 30 * DAY];

/** El paso redondo más pequeño con el que `span` se divide en `count` partes como mucho. */
function niceStep(span: number, count: number): number {
  const raw = span / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  return [1, 2, 2.5, 5, 10].map((factor) => factor * magnitude).find((step) => span / step <= count) ?? raw;
}

interface Tick {
  at: number;
  text: string;
  isZero?: boolean;
}

export interface CumulativeLayout {
  plot: { left: number; right: number; top: number; bottom: number };
  zero: number;
  valueTicks: readonly Tick[];
  timeTicks: readonly Tick[];
  coordinates: readonly { x: number; y: number }[];
  line: string;
  area: string;
}

/** `points`: al menos dos. */
export function cumulativeLayout(points: readonly Point[], width: number, height: number): CumulativeLayout {
  const values = points.map((point) => point.value);
  const lowest = Math.min(0, ...values);
  const highest = Math.max(0, ...values);
  const step = niceStep(lowest === highest ? 1 : highest - lowest, 4);
  const low = Math.floor(lowest / step - 1e-9) * step;
  const high = Math.ceil((lowest === highest ? 1 : highest) / step + 1e-9) * step;

  const levels = [];
  for (let value = low; value <= high + step / 2; value += step) levels.push(Math.abs(value) < step / 1e6 ? 0 : value);
  const texts = levels.map((value) => amount(value).replace(/[.,]00$/, ""));
  const plot = {
    left: 12 + Math.max(...texts.map((text) => text.length)) * 7,
    right: width - 96, // sitio para el valor final
    top: 12,
    bottom: height - 26,
  };
  const start = points[0]?.time ?? 0;
  const end = Math.max(points.at(-1)?.time ?? 0, start + 60);
  const x = (time: number) => plot.left + ((time - start) / (end - start)) * (plot.right - plot.left);
  const y = (value: number) => plot.top + ((high - value) / (high - low)) * (plot.bottom - plot.top);
  const zero = y(0);

  const coordinates = points.map((point) => ({ x: x(point.time), y: y(point.value) }));
  const line = coordinates.map((at, index) => `${index ? "L" : "M"}${at.x.toFixed(1)},${at.y.toFixed(1)}`).join(" ");
  const base = zero.toFixed(1);
  return {
    plot,
    zero,
    valueTicks: levels.map((value, index) => ({ at: y(value), text: texts[index] ?? "", isZero: value === 0 })),
    timeTicks: timeTicks(start, end, plot.right - plot.left).map(({ at, text }) => ({ at: x(at), text })),
    coordinates,
    line,
    area: `${line} L${coordinates.at(-1)?.x.toFixed(1)},${base} L${coordinates[0]?.x.toFixed(1)},${base} Z`,
  };
}

/** Horas si abarca pocos días; si no, días. */
function timeTicks(start: number, end: number, width: number): Tick[] {
  const span = end - start;
  const count = Math.max(2, Math.floor(width / 120));
  const step = TIME_STEPS.find((candidate) => span / candidate <= count) ?? 30 * DAY;
  const format = step < DAY ? formats.hours : formats.days;
  const ticks = [];
  for (let time = Math.ceil(start / step) * step; time <= end; time += step) {
    ticks.push({ at: time, text: format.format(time * 1000) });
  }
  return ticks;
}
