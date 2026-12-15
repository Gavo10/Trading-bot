import { type KeyboardEvent, type PointerEvent, useId, useLayoutEffect, useRef, useState } from "react";
import type { HistoryResponse } from "@/shared/api/contract";
import { type Clock, momentText, money } from "@/shared/trading/history";
import { useElementSize } from "@/shared/ui/useElementSize";
import { closedText } from "../lib/analysisText";
import { type Point, sourceText } from "../lib/board";
import { type CumulativeLayout, cumulativeLayout } from "../lib/cumulativeChart";

type Info = Pick<HistoryResponse, "currency" | "symbols">;

interface Props {
  points: readonly Point[];
  info: Info;
  clock: Clock;
}

const sideOf = (value: number) => (value >= 0 ? "gain" : "loss");

/** El resultado acumulado. El ratón, o ← y → con el teclado, marcan cada operación. */
export function CumulativeChart({ points, info, clock }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const { width, height } = useElementSize(box);
  const signature = points.map(({ time, value }) => `${time}:${value.toFixed(2)}`).join();
  const [marked, setMarked] = useState<{ signature: string; index: number } | null>(null);
  const active = marked?.signature === signature ? marked.index : null; // con otros puntos ya no corresponde
  const mark = (index: number) => setMarked({ signature, index });
  const last = points.length - 1;
  const layout = width && height ? cumulativeLayout(points, width, height) : null;
  const total = points[last]?.value ?? 0;

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === "Escape") return setMarked(null);
    const from = active ?? last;
    const targets: Readonly<Record<string, number>> = { ArrowLeft: from - 1, ArrowRight: from + 1, Home: 0, End: last };
    const target = targets[event.key];
    if (target === undefined) return;
    event.preventDefault();
    mark(Math.min(Math.max(target, 0), last));
  };

  const point = active === null ? undefined : points[active];
  const at = active === null ? undefined : layout?.coordinates[active];
  return (
    <div
      className="analysis-chart"
      ref={box}
      role="slider"
      tabIndex={0}
      aria-label={
        `Resultado acumulado de ${closedText(last)}: con las flechas izquierda y derecha se recorren. ` +
        "Están también en la tabla «Operaciones»."
      }
      aria-valuemin={0}
      aria-valuemax={last}
      aria-valuenow={active ?? last}
      aria-valuetext={pointText(point ?? points[last], info, clock)}
      onKeyDown={onKeyDown}
      onFocus={() => {
        if (active === null) mark(last);
      }}
      onBlur={() => setMarked(null)}
    >
      {layout && (
        <>
          <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
            <Axes layout={layout} height={height} />
            <Curve layout={layout} width={width} height={height} total={money(total, info.currency)} isUp={total >= 0} />
            {point && at && (
              <g>
                <line className="cross-line" x1={at.x} x2={at.x} y1={layout.plot.top} y2={layout.plot.bottom} />
                <circle className={`dot ${sideOf(point.value)}`} cx={at.x} cy={at.y} r={4} />
              </g>
            )}
            <rect
              className="hit"
              x={layout.plot.left}
              y={0}
              width={Math.max(layout.plot.right - layout.plot.left, 0)}
              height={height}
              onPointerMove={(event) => mark(nearest(layout, event))}
              onPointerLeave={() => setMarked(null)}
            />
          </svg>
          {point && at && <Tip point={point} at={at} area={{ width, height }} info={info} clock={clock} />}
        </>
      )}
    </div>
  );
}

/** «+12.50 USD, 12 jun 14:30» */
function pointText(point: Point | undefined, info: Info, clock: Clock): string {
  const value = money(point?.value ?? 0, info.currency);
  return point?.row ? `${value}, ${momentText(clock, point.row.close_time, point.row.close_utc)}` : value;
}

function nearest({ coordinates }: CumulativeLayout, event: PointerEvent<SVGRectElement>): number {
  const left = event.currentTarget.ownerSVGElement?.getBoundingClientRect().left ?? 0;
  const distances = coordinates.map(({ x }) => Math.abs(x - (event.clientX - left)));
  return distances.indexOf(Math.min(...distances));
}

function Axes({ layout: { plot, valueTicks, timeTicks }, height }: { layout: CumulativeLayout; height: number }) {
  return (
    <>
      {valueTicks.map(({ at, text, isZero }) => (
        <g key={text}>
          <line className={isZero ? "baseline" : "grid"} x1={plot.left} x2={plot.right} y1={at} y2={at} />
          <text className="tick y" x={plot.left - 8} y={at + 4}>
            {text}
          </text>
        </g>
      ))}
      {timeTicks.map(({ at, text }) => (
        <text key={at} className="tick x" x={at} y={height - 6}>
          {text}
        </text>
      ))}
    </>
  );
}

interface CurveProps {
  layout: CumulativeLayout;
  width: number;
  height: number;
  total: string;
  isUp: boolean;
}

/** Azul por encima del cero y roja por debajo, con el total al final. */
function Curve({ layout: { zero, line, area, coordinates }, width, height, total, isUp }: CurveProps) {
  const id = useId();
  const end = coordinates.at(-1);
  const halves = [
    { side: "gain", y: 0, height: zero },
    { side: "loss", y: zero, height: height - zero },
  ];
  return (
    <>
      {halves.map(({ side, ...half }) => (
        <g key={side} clipPath={`url(#${id}-${side})`}>
          <clipPath id={`${id}-${side}`}>
            <rect x={0} width={width} {...half} />
          </clipPath>
          <path className={`wash ${side}`} d={area} />
          <path className={`line ${side}`} d={line} />
        </g>
      ))}
      {end && (
        <>
          <circle className={`dot ${isUp ? "gain" : "loss"}`} cx={end.x} cy={end.y} r={4} />
          <text className="end-label" x={end.x + 10} y={end.y + 4}>
            {total}
          </text>
        </>
      )}
    </>
  );
}

interface TipProps {
  point: Point;
  at: { x: number; y: number };
  area: { width: number; height: number };
  info: Info;
  clock: Clock;
}

const TIP_GAP = 14;

function Tip({ point: { row, value }, at, area, info, clock }: TipProps) {
  const tip = useRef<HTMLDivElement>(null);

  // Su tamaño depende del texto: se mide para que no se salga de la gráfica.
  useLayoutEffect(() => {
    const element = tip.current;
    if (!element) return;
    const { offsetWidth, offsetHeight } = element;
    const right = at.x + TIP_GAP;
    const left = right + offsetWidth > area.width ? at.x - TIP_GAP - offsetWidth : right;
    element.style.left = `${Math.max(0, left)}px`;
    element.style.top = `${Math.max(0, Math.min(at.y - offsetHeight / 2, area.height - offsetHeight))}px`;
  });

  return (
    <div className="chart-tip" ref={tip}>
      <strong>Acumulado {money(value, info.currency)}</strong>
      {row ? (
        <>
          <span>{momentText(clock, row.close_time, row.close_utc)}</span>
          <span>
            {sourceText(row)} · {info.symbols[row.symbol] ?? row.symbol}
          </span>
          <span>Esta operación: {money(row.profit, info.currency)}</span>
        </>
      ) : (
        <span>Antes de la primera operación</span>
      )}
    </div>
  );
}
