import { useRef } from "react";
import type { Day } from "@/shared/api/contract";
import { signedAmount } from "@/shared/lib/format";
import { useElementSize } from "@/shared/ui/useElementSize";
import { cumulative } from "../lib/month";

const PAD = { top: 16, right: 12, bottom: 18, left: 12 };
const shortDay = new Intl.DateTimeFormat("es", { day: "numeric", month: "short", timeZone: "UTC" });
const dayOf = (iso: string) => shortDay.format(new Date(`${iso}T00:00:00Z`));

interface Props {
  days: readonly Day[];
  currency: string;
  today: string;
}

/** El resultado acumulado del mes, día a día: sube con lo que se gana y baja con lo que se pierde. */
export function DailyLine({ days, currency, today }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const { width, height } = useElementSize(box);
  const points = cumulative(days, today);
  const totals = [0, ...points.map((point) => point.total)];
  const low = Math.min(...totals);
  const high = Math.max(...totals);
  const span = high - low || 1;
  const x = (k: number) => PAD.left + (k / Math.max(days.length - 1, 1)) * (width - PAD.left - PAD.right);
  const y = (value: number) => PAD.top + ((high - value) / span) * (height - PAD.top - PAD.bottom);
  const path = points.map((point, k) => `${k ? "L" : "M"}${x(k).toFixed(1)},${y(point.total).toFixed(1)}`).join("");
  const last = points.at(-1);
  return (
    <div className="daily-line" ref={box}>
      {width > 0 && height > 0 && (
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Resultado acumulado del mes">
          <line className="baseline" x1={PAD.left} x2={width - PAD.right} y1={y(0)} y2={y(0)} />
          {path && <path className={`curve ${last && last.total < 0 ? "loss" : "gain"}`} d={path} />}
          {points.map((point, k) => (
            <circle key={point.date} className={point.profit > 0 ? "point gain" : point.profit < 0 ? "point loss" : "point"} cx={x(k)} cy={y(point.total)} r={point.profit ? 3 : 1.5}>
              <title>{`${dayOf(point.date)}: ${signedAmount(point.profit)} ${currency} · acumulado ${signedAmount(point.total)} ${currency}`}</title>
            </circle>
          ))}
          {days[0] && <text className="axis-label" x={PAD.left} y={height - 4}>{dayOf(days[0].date)}</text>}
          {days.at(-1) && (
            <text className="axis-label end" x={width - PAD.right} y={height - 4}>
              {dayOf(days.at(-1)?.date ?? "")}
            </text>
          )}
        </svg>
      )}
    </div>
  );
}
