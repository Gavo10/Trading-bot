import { useState } from "react";
import { useLive } from "@/shared/live/LiveProvider";
import { AGENT_NAMES, type AgentName } from "@/shared/trading/names";
import { useAgentSwitch } from "../hooks/useAgentSwitch";
import { statusOf } from "../lib/agentInfo";
import { statusTitle } from "../lib/agentStatus";
import { AgentInfoDialog } from "./AgentInfoDialog";
import "./agents.css";

const AGENTS: readonly AgentName[] = ["patterns", "telegram", "zones", "ict"];

export function AgentsCard() {
  return (
    <section className="card kpi agents-card" aria-labelledby="agents-title">
      <h2 className="kpi-label" id="agents-title">
        Agentes activos
      </h2>
      <div className="agents-grid">
        {AGENTS.map((agent) => (
          <AgentItem key={agent} agent={agent} />
        ))}
      </div>
    </section>
  );
}

/** Su casilla, su nombre y, debajo, su estado. El nombre y el estado abren la explicación. */
function AgentItem({ agent }: { agent: AgentName }) {
  const { isChecked, isDisabled, error, toggle } = useAgentSwitch(agent);
  const [isInfoOpen, setInfoOpen] = useState(false);
  const kind = useLive((state) => statusOf(agent, state).kind);
  const text = useLive((state) => statusOf(agent, state).text);
  const title = useLive((state) => statusTitle(statusOf(agent, state)));
  const openInfo = () => setInfoOpen(true);
  return (
    <div className="agent-item">
      <div className="agent">
        <input
          type="checkbox"
          aria-label={`Activar: ${AGENT_NAMES[agent]}`}
          checked={isChecked}
          disabled={isDisabled}
          onChange={(event) => toggle(event.target.checked)}
        />
        <button type="button" className="agent-name" aria-haspopup="dialog" onClick={openInfo}>
          {AGENT_NAMES[agent]}
        </button>
      </div>
      <button
        type="button"
        className="agent-status"
        aria-haspopup="dialog"
        data-status={kind}
        title={title}
        onClick={openInfo}
      >
        {text}
      </button>
      {error && (
        <p className="kpi-sub warn" role="alert">
          {error}
        </p>
      )}
      {isInfoOpen && <AgentInfoDialog agent={agent} onClose={() => setInfoOpen(false)} />}
    </div>
  );
}
