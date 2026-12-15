import { useEffect, useRef, useState } from "react";
import type { DailyGroup } from "@/shared/api/contract";
import { signedAmount } from "@/shared/lib/format";
import { type DailyBar, dailyLayout } from "../lib/dailyChart";

const shortDay = new Intl.DateTimeFormat("es", { weekday: "short", day: "numeric", timeZone: "UTC" });
const longDay = new Intl.DateTimeFormat("es", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" });
const toDate = (iso: string) => new Date(`${iso}T00:00:00Z`);

/** Una barra por día; el último es hoy. */
export function DailyChart({ days, currency }: DailyGroup) {
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });

  useEffect(() => {
    const element = box.current;
    if (!element) return undefined;
    const observer = new ResizeObserver(() => setSize({ width: element.clientWidth, height: element.clientHeight }));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const { width, height } = size;
  const { base, band, bars } = dailyLayout(days, width, height);
  return (
    <div className="daily-chart" ref={box}>
      {width > 0 && height > 0 && (
        <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Resultado por día">
          <line className="baseline" x1={0} x2={width} y1={base} y2={base} />
          {bars.map((bar, index) => (
            <DayBar
              key={bar.day.date}
              bar={bar}
              band={band}
              height={height}
              currency={currency}
              isToday={index === bars.length - 1}
            />
          ))}
        </svg>
      )}
    </div>
  );
}

interface DayBarProps {
  bar: DailyBar;
  band: number;
  height: number;
  currency: string;
  isToday: boolean;
}

function DayBar({ bar, band, height, currency, isToday }: DayBarProps) {
  const { date, profit, trades } = bar.day;
  const hasResult = trades > 0 || profit !== 0;
  const closed = trades === 1 ? "1 operación cerrada" : `${trades} operaciones cerradas`;
  const detail = hasResult ? `${signedAmount(profit)} ${currency} · ${closed}` : "sin operaciones";
  return (
    <g className="day">
      <title>{`${longDay.format(toDate(date))}: ${detail}`}</title>
      <rect className="hit" x={bar.x} y={0} width={band} height={height} />
      {bar.path && <path className={`bar ${profit > 0 ? "gain" : "loss"}`} d={bar.path} />}
      {hasResult && (
        <text className="value" x={bar.center} y={bar.labelY}>
          {signedAmount(profit)}
        </text>
      )}
      <text className={isToday ? "day-label today" : "day-label"} x={bar.center} y={height - 4}>
        {isToday ? "Hoy" : shortDay.format(toDate(date))}
      </text>
    </g>
  );
}
