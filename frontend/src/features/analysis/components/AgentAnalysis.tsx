import type { HistoryResponse } from "@/shared/api/contract";
import type { Polled } from "@/shared/api/usePolling";
import { percent, signClass } from "@/shared/lib/format";
import type { Mode } from "@/shared/live/state";
import { type Clock, money, staleText } from "@/shared/trading/history";
import { analysisNote, averageDetail, oddsDetail, resultDetail, successDetail, successLabel } from "../lib/analysisText";
import { type AgentBoard, agentBoard, cumulativePoints, isPicked, togglePick } from "../lib/board";
import { ANALYZED_AGENTS, type AgentFilters as Filters, type AnalyzedAgent } from "../lib/choice";
import { AgentFilters } from "./AgentFilters";
import { Breakdown } from "./Breakdown";
import { CumulativeChart } from "./CumulativeChart";
import { TradesTable } from "./TradesTable";

interface Props {
  loaded: Polled<HistoryResponse>;
  agent: AnalyzedAgent;
  chosen: Filters;
  onChange: (change: Partial<Filters>) => void;
  clock: Clock;
  mode: Mode | undefined;
}

export function AgentAnalysis({ loaded: { data, at, error }, agent, chosen, onChange, clock, mode }: Props) {
  if (!data) return <Note error={error} text={error ?? "Cargando…"} />;
  const board = agentBoard(data, agent, chosen);
  return (
    <>
      <AgentFilters board={board} onChange={onChange} />
      <Note error={error} text={error === null ? analysisNote(board, clock, mode) : staleText(error, at)} />
      {board.closed.length > 0 && (
        <div className={error === null ? "analysis-body" : "analysis-body old-rows"}>
          <Board board={board} info={data} onChange={onChange} clock={clock} mode={mode} />
        </div>
      )}
    </>
  );
}

function Note({ text, error }: { text: string; error: string | null }) {
  return (
    <p className={error === null ? "kpi-sub" : "kpi-sub warn"} role="status">
      {text}
    </p>
  );
}

interface BoardProps extends Pick<Props, "onChange" | "clock" | "mode"> {
  board: AgentBoard;
  info: Pick<HistoryResponse, "currency" | "symbols">;
}

function Board({ board, info, onChange, clock, mode }: BoardProps) {
  const { sourceLabel } = ANALYZED_AGENTS[board.agent];
  const { filters, bySource, byProbability } = board;
  const points = cumulativePoints(board.closed, clock);
  const success = successLabel(mode);
  const breakdown = {
    success,
    currency: info.currency,
    filters,
    onPick: (pick: Partial<Filters>) => onChange(togglePick(filters, pick)),
  };
  return (
    <>
      <Figures board={board} currency={info.currency} success={success} />
      <section className="analysis-block" aria-labelledby="analysis-chart-title">
        <h3 id="analysis-chart-title">Resultado acumulado</h3>
        <CumulativeChart points={points} info={info} clock={clock} />
      </section>
      <div className="analysis-tables">
        <Breakdown title={`Por ${sourceLabel.toLowerCase()}`} heading={sourceLabel} groups={bySource} {...breakdown}>
          {bySource.some((group) => isPicked(filters, group.pick))
            ? "Clic en la fila otra vez para ver todas."
            : "Clic en una fila para ver solo esa."}
        </Breakdown>
        <Breakdown
          title="Por probabilidad de éxito al abrir"
          heading="Probabilidad"
          groups={byProbability}
          {...breakdown}
        />
      </div>
      <TradesTable points={points} info={info} clock={clock} sourceLabel={sourceLabel} />
    </>
  );
}

function Figures({ board, currency, success }: { board: AgentBoard; currency: string; success: string }) {
  const { stats } = board;
  const average = stats.total / stats.count;
  return (
    <div className="analysis-figures">
      <div className="analysis-hero">
        <span className="kpi-label">Resultado</span>
        <span className={`analysis-hero-value ${signClass(stats.total)}`}>{money(stats.total, currency)}</span>
        <span className="kpi-sub">{resultDetail(board, currency)}</span>
      </div>
      <div
        className="kpi"
        title={
          "Las que cerraron con ganancia. «En cero»: tocaron TP1, el SL pasó a la entrada y el precio volvió; ni ganaron " +
          "ni perdieron."
        }
      >
        <span className="kpi-label">{success}</span>
        <span className="kpi-value">{percent(stats.winRate)}</span>
        <span className="kpi-sub">{successDetail(stats)}</span>
      </div>
      <div
        className="kpi"
        title={
          "Probabilidad de llegar a TP1 antes que al SL que se le dio a cada operación al abrirla, frente a cuántas lo " +
          "lograron."
        }
      >
        <span className="kpi-label">Probabilidad media al abrir</span>
        <span className="kpi-value">{percent(stats.odds?.average)}</span>
        <span className="kpi-sub">{oddsDetail(stats)}</span>
      </div>
      <div className="kpi">
        <span className="kpi-label">Por operación</span>
        <span className={`kpi-value ${signClass(average)}`}>{money(average, currency)}</span>
        <span className="kpi-sub">{averageDetail(stats, currency)}</span>
      </div>
    </div>
  );
}
