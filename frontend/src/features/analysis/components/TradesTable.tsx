import type { HistoryResponse } from "@/shared/api/contract";
import { percent, signClass } from "@/shared/lib/format";
import { type Clock, momentText, money } from "@/shared/trading/history";
import { type Point, sourceText } from "../lib/board";

interface Props {
  points: readonly Point[];
  info: Pick<HistoryResponse, "currency" | "symbols">;
  clock: Clock;
  sourceLabel: string;
}

/** La gráfica en tabla, de la más reciente a la más antigua. */
export function TradesTable({ points, info, clock, sourceLabel }: Props) {
  const trades = points.flatMap(({ row, value }) => (row ? { row, value } : [])).toReversed();
  const hasSymbols = new Set(trades.map(({ row }) => row.symbol)).size > 1;
  return (
    <details className="analysis-block analysis-trades">
      <summary>Operaciones ({trades.length})</summary>
      <div className="analysis-trades-scroll">
        <table className="analysis-table">
          <thead>
            <tr>
              <th>Cierre</th>
              {hasSymbols && <th>Instrumento</th>}
              <th>{sourceLabel}</th>
              <th className="num">Prob.</th>
              <th className="num">Resultado</th>
              <th className="num">Acumulado</th>
            </tr>
          </thead>
          <tbody>
            {trades.map(({ row, value }) => (
              <tr key={row.position}>
                <td>{momentText(clock, row.close_time, row.close_utc)}</td>
                {hasSymbols && <td>{info.symbols[row.symbol] ?? row.symbol}</td>}
                <td>{sourceText(row)}</td>
                <td className="num">{percent(row.prob_open)}</td>
                <td className={`num ${signClass(row.profit)}`}>{money(row.profit, info.currency)}</td>
                <td className="num">{money(value, info.currency)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
