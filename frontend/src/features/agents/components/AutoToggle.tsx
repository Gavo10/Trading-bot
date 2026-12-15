import { useState } from "react";
import { useLive } from "@/shared/live/LiveProvider";
import { useAgentSwitch } from "../hooks/useAgentSwitch";
import { statusOf } from "../lib/agentInfo";
import { statusTitle } from "../lib/agentStatus";
import { AgentInfoDialog } from "./AgentInfoDialog";

/** «Ejecutar solas»: abre sola cada posible trade nuevo que el backtest no dé por perdedor. */
export function AutoToggle() {
  const { isChecked, isDisabled, error, toggle } = useAgentSwitch("auto");
  const [isInfoOpen, setInfoOpen] = useState(false);
  const kind = useLive((state) => statusOf("auto", state).kind);
  const title = useLive((state) => {
    const status = statusOf("auto", state);
    return `${status.text}\n${statusTitle(status)}`;
  });
  return (
    <>
      <div className="auto-toggle" data-status={kind} title={title}>
        <label>
          <input
            type="checkbox"
            checked={isChecked}
            disabled={isDisabled}
            onChange={(event) => toggle(event.target.checked)}
          />{" "}
          Ejecutar solas
        </label>
        <button
          type="button"
          className="agent-name"
          aria-haspopup="dialog"
          aria-label="Qué hace «Ejecutar solas»"
          onClick={() => setInfoOpen(true)}
        />
      </div>
      {error && (
        <p className="kpi-sub warn" role="alert">
          {error}
        </p>
      )}
      {isInfoOpen && <AgentInfoDialog agent="auto" onClose={() => setInfoOpen(false)} />}
    </>
  );
}
