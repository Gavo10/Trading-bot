import { useState } from "react";
import { ApiError, request } from "@/shared/api/client";
import { useConnection, useLive } from "@/shared/live/LiveProvider";
import { type LiveState, isRealAccount } from "@/shared/live/state";
import type { AgentName } from "@/shared/trading/names";
import { realAccountWarning } from "../lib/agentInfo";
import { youtubeAgent } from "../lib/youtubeInfo";

function isEnabled(agent: AgentName, state: LiveState): boolean | null {
  switch (agent) {
    case "patterns":
      return state.patternsAgent?.enabled ?? null;
    case "telegram":
      return state.telegram?.agent.enabled ?? null;
    case "zones":
      return state.zonesAgent?.enabled ?? null;
    case "ict":
      return state.ictAgent?.enabled ?? null;
    case "auto":
      return state.autoAgent?.enabled ?? null;
    default:
      return youtubeAgent(state, agent)?.enabled ?? null;
  }
}

/** La casilla de un agente. `requested`: lo pedido mientras el servidor no responde. */
export function useAgentSwitch(agent: AgentName) {
  const { store } = useConnection();
  const enabled = useLive((state) => isEnabled(agent, state));
  const [requested, setRequested] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);

  const toggle = async (next: boolean) => {
    const warning = isRealAccount(store.get()) ? realAccountWarning(agent, store.get()) : null;
    if (next && warning && !window.confirm(warning)) return;
    setRequested(next);
    setError(null);
    try {
      const response = await request("PUT /api/agents/{name}", {
        path: { name: agent },
        query: {},
        body: { enabled: next },
      });
      store.set({
        ...store.get(),
        telegram: response.telegram,
        zonesAgent: response.zones_agent,
        ictAgent: response.ict_agent,
        strategyAgents: response.strategy_agents,
        autoAgent: response.auto_agent,
        patternsAgent: response.patterns_agent,
      });
    } catch (failure) {
      if (!(failure instanceof ApiError)) throw failure;
      setError(failure.message);
    } finally {
      setRequested(null);
    }
  };
  return {
    isChecked: requested ?? enabled ?? false,
    isDisabled: enabled === null || requested !== null,
    error,
    toggle: (next: boolean) => void toggle(next),
  };
}
