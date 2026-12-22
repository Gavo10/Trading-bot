import { type ReactNode, useId } from "react";
import { percent, signClass } from "@/shared/lib/format";
import { money } from "@/shared/trading/history";
import { type Group, isPicked } from "../lib/board";
import type { AgentFilters } from "../lib/choice";

interface Props {
  title: string;
  heading: string;
  groups: readonly Group[];
  success: string;
  currency: string;
  filters: AgentFilters;
  onPick: (pick: Group["pick"]) => void;
  /** Lo que se dice debajo. */
  children?: ReactNode;
}

/** Cada grupo con sus cifras y una barra que crece desde el cero. Clic en una fila: filtrar por ella. */
export function Breakdown({ title, heading, groups, success, currency, filters, onPick, children }: Props) {
  const id = useId();
  const largest = Math.max(...groups.map((group) => Math.abs(group.stats.total)), 0);
  return (
    <section className="analysis-block" aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>{title}</h3>
      <table className="analysis-table" aria-describedby={children ? `${id}-hint` : undefined}>
        <thead>
          <tr>
            <th>{heading}</th>
            <th className="num">Operaciones</th>
            <th className="num" title="Las que cerraron con ganancia (las que quedaron en cero no cuentan)">
              {success}
            </th>
            <th className="num" title="Probabilidad media de llegar a TP1 antes que al SL, calculada al abrir">
              Prob. media
            </th>
            <th className="num">Resultado</th>
            <th className="bar-col">
              <span className="visually-hidden">Resultado en barra</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {groups.map(({ label, pick, stats }) => {
            const picked = isPicked(filters, pick);
            return (
              <tr key={label} className={picked ? "pick picked" : "pick"} onClick={() => onPick(pick)}>
                <td>
                  {/* El clic del botón llega a la fila. */}
                  <button type="button" className="pick-button" aria-pressed={picked}>
                    {label}
                  </button>
                </td>
                <td className="num">{stats.count}</td>
                <td className="num">{percent(stats.winRate)}</td>
                <td className="num">{percent(stats.odds?.average)}</td>
                <td className={`num ${signClass(stats.total)}`}>{money(stats.total, currency)}</td>
                <td className="bar-col" title={`${label}: ${money(stats.total, currency)}`}>
                  <div className="dbar">
                    {stats.total !== 0 && (
                      <span
                        className={`dbar-fill ${signClass(stats.total)}`}
                        style={{ width: `${Math.max(1, (Math.abs(stats.total) / largest) * 50)}%` }}
                      />
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {children && (
        <p id={`${id}-hint`} className="kpi-sub">
          {children}
        </p>
      )}
    </section>
  );
}
