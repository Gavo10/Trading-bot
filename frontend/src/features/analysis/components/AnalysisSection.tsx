import { useCallback } from "react";
import { request } from "@/shared/api/client";
import { usePolling } from "@/shared/api/usePolling";
import { useLive } from "@/shared/live/LiveProvider";
import { HISTORY_REFRESH_MS, loadHistory, savedClock } from "@/shared/trading/history";
import { RefreshButton } from "@/shared/ui/RefreshButton";
import "@/shared/ui/filters.css";
import { useAnalysisChoice } from "../hooks/useAnalysisChoice";
import { analysisTitle } from "../lib/analysisText";
import { ANALYSIS_TABS, ANALYZED_AGENTS, type AnalysisTab, FIBONACCI } from "../lib/choice";
import { AgentAnalysis } from "./AgentAnalysis";
import { FibonacciAnalysis } from "./FibonacciAnalysis";
import "./analysis.css";

/**
 * Un tablero por agente con el resultado de sus operaciones y, aparte, Fibonacci, que no es de ningún agente. `isActive`:
 * la sección se ve.
 */
export function AnalysisSection({ isActive }: { isActive: boolean }) {
  const mode = useLive((state) => state.instrument?.mode);
  const [choice, change] = useAnalysisChoice();
  const { agent, fibTf } = choice;
  const isFibonacci = agent === FIBONACCI;
  const loadFibonacci = useCallback(
    () => request("GET /api/fibonacci", { path: {}, query: { timeframe: fibTf } }),
    [fibTf],
  );
  const history = usePolling(loadHistory, isActive && !isFibonacci, HISTORY_REFRESH_MS);
  const fibonacci = usePolling(loadFibonacci, isActive && isFibonacci, HISTORY_REFRESH_MS);
  const { isLoading, refresh } = isFibonacci ? fibonacci : history;

  return (
    <section className="analysis-view" aria-labelledby="analysis-title" hidden={!isActive}>
      <div className="card analysis-card">
        <div className="card-head">
          <h2 id="analysis-title">{isFibonacci ? "Análisis · Fibonacci en el oro" : analysisTitle(mode)}</h2>
          <RefreshButton label="Actualizar análisis" isLoading={isLoading} onClick={refresh} />
        </div>
        <Tabs current={agent} onChange={(next) => change({ agent: next })} />
        {isFibonacci ? (
          <FibonacciAnalysis loaded={fibonacci} timeframe={fibTf} onTimeframe={(next) => change({ fibTf: next })} />
        ) : (
          <AgentAnalysis loaded={history} agent={agent} chosen={choice} onChange={change} clock={savedClock()} mode={mode} />
        )}
      </div>
    </section>
  );
}

function Tabs({ current, onChange }: { current: AnalysisTab; onChange: (tab: AnalysisTab) => void }) {
  return (
    <fieldset className="analysis-agents" aria-label="Qué analizar">
      {ANALYSIS_TABS.map((tab) => {
        const isFibonacci = tab === FIBONACCI;
        return (
          <button
            key={tab}
            type="button"
            aria-pressed={tab === current}
            className={isFibonacci ? "analysis-tool" : undefined}
            title={
              isFibonacci
                ? "No es un agente: cómo podrían usarse el retroceso y la extensión de Fibonacci en el oro"
                : undefined
            }
            onClick={() => {
              if (tab !== current) onChange(tab);
            }}
          >
            {isFibonacci ? "Fibonacci" : ANALYZED_AGENTS[tab].name}
          </button>
        );
      })}
    </fieldset>
  );
}
