import { useRef } from "react";
import type { FibonacciResponse, Study } from "@/shared/api/contract";
import type { Polled } from "@/shared/api/usePolling";
import { exactPercent, percent, signClass } from "@/shared/lib/format";
import { staleText } from "@/shared/trading/history";
import { Segmented } from "@/shared/ui/Segmented";
import { useImpulseChart } from "../hooks/useImpulseChart";
import { FIB_TIMEFRAMES, type FibTimeframe } from "../lib/choice";
import {
  NO_STUDY_TEXT,
  fibonacciNote,
  impulseText,
  rewardText,
  studyConclusion,
  studyNote,
  targetTitle,
  thousands,
  usageTips,
} from "../lib/fibonacci";

const TIMEFRAMES = FIB_TIMEFRAMES.map((value) => ({ value, label: value }));

interface Props {
  loaded: Polled<FibonacciResponse>;
  timeframe: FibTimeframe;
  onTimeframe: (timeframe: FibTimeframe) => void;
}

/** El impulso de ahora, cómo podrían usarse su retroceso y su extensión, y qué habría pasado en el historial. */
export function FibonacciAnalysis({ loaded: { data, at, error }, timeframe, onTimeframe }: Props) {
  const note = error !== null ? staleText(error, at) : data ? fibonacciNote(data) : "Cargando…";
  return (
    <>
      <div className="filters fib-toolbar">
        <Segmented label="Temporalidad" options={TIMEFRAMES} value={timeframe} onChange={onTimeframe} />
        <p className={error === null ? "kpi-sub" : "kpi-sub warn"} role="status">
          {note}
        </p>
      </div>
      {data && (
        <div className={error === null ? "fib-view" : "fib-view old-rows"}>
          <div className="fib-top">
            <CurrentImpulse key={data.timeframe} data={data} />
            <section className="analysis-block" aria-labelledby="fib-how-title">
              <h3 id="fib-how-title">Cómo podría usarse</h3>
              <ol className="fib-text fib-list">
                {usageTips(data).map(({ title, text }) => (
                  <li key={title}>
                    <b>{title}</b> {text}
                  </li>
                ))}
              </ol>
            </section>
          </div>
          <section className="analysis-block" aria-labelledby="fib-study-title">
            <h3 id="fib-study-title">Qué habría pasado en el historial</h3>
            {data.study ? <StudyTable study={data.study} data={data} /> : <p className="kpi-sub">{NO_STUDY_TEXT}</p>}
          </section>
        </div>
      )}
    </>
  );
}

function CurrentImpulse({ data }: { data: FibonacciResponse }) {
  const container = useRef<HTMLDivElement>(null);
  useImpulseChart(container, data);
  return (
    <section className="analysis-block" aria-labelledby="fib-now-title">
      <h3 id="fib-now-title">El impulso de ahora</h3>
      <div className="fib-chart" ref={container} role="img" aria-labelledby="fib-now-title" aria-describedby="fib-now" />
      <p id="fib-now" className="fib-text">
        {impulseText(data)}
      </p>
    </section>
  );
}

function StudyTable({ study, data }: { study: Study; data: FibonacciResponse }) {
  return (
    <>
      <p className="kpi-sub">{studyNote(study, data)}</p>
      <div className="fib-table-scroll">
        <table className="analysis-table fib-table">
          <thead>
            <tr>
              <th>Entrada en el retroceso</th>
              <th className="num">Entradas</th>
              <th className="num">TP en B (0 %)</th>
              <th className="num">TP en 127.2 %</th>
              <th className="num">TP en 161.8 %</th>
            </tr>
          </thead>
          <tbody>
            {study.rows.map((row) => (
              <tr key={row.ratio} className={row.fib ? undefined : "control"}>
                <td title={row.fib ? undefined : "No es de Fibonacci: está para comparar"}>
                  <b>{exactPercent(row.ratio)}</b>
                  {!row.fib && " · control"}
                </td>
                <td className="num">{thousands(row.trades)}</td>
                {row.targets.map((target) =>
                  target.hit === null || target.avg_r === null ? (
                    <td key={target.ratio} className="num">
                      —
                    </td>
                  ) : (
                    <td key={target.ratio} className="num" title={targetTitle(row, target)}>
                      {percent(target.hit)} · <span className={signClass(target.avg_r)}>{rewardText(target.avg_r)}</span>
                    </td>
                  ),
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="fib-text">{studyConclusion(study)}</p>
    </>
  );
}
