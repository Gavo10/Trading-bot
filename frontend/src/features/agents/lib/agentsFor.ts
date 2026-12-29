import type { BacktestView, StrategyResult } from "@/shared/api/contract";
import type { LiveState } from "@/shared/live/state";
import { type AgentName, PATTERN_SETUPS, YOUTUBE_AGENTS, ZONE_SETUPS, isYoutubeAgent } from "@/shared/trading/names";
import { youtubeSymbols } from "./youtubeInfo";

/** Los agentes de la tarjeta, en este orden. */
export const CARD_AGENTS: readonly AgentName[] = ["patterns", "telegram", "zones", "ict", ...YOUTUBE_AGENTS];

const SETUPS: Readonly<Partial<Record<AgentName, readonly string[]>>> = {
  patterns: PATTERN_SETUPS,
  zones: ZONE_SETUPS,
  ict: ["ict"],
  ...Object.fromEntries(YOUTUBE_AGENTS.map((agent) => [agent, [agent]])),
};

/** Pasa el filtro del agente: con «rentable», solo lo rentable; si no, todo lo que no pierde. */
const passes = (result: StrategyResult, gate: BacktestView["gate"]) =>
  result.trades > 0 && (gate === "rentable" ? result.verdict === "rentable" : result.verdict !== "no rentable");

/**
 * Los agentes que tienen sentido en el símbolo que se mira: Telegram solo en el principal, ICT y los de YouTube solo en
 * sus símbolos, y
 * los de estrategias solo si alguna de las suyas pasa el backtest en ese símbolo. Mientras el backtest no está, se
 * enseñan, para que no aparezcan y desaparezcan al arrancar.
 */
export function agentsFor(state: LiveState): AgentName[] {
  const symbol = state.symbolKey;
  if (symbol === null) return [...CARD_AGENTS];
  const results = state.backtest?.ready ? state.backtest.symbols[symbol] : undefined;
  return CARD_AGENTS.filter((agent) => {
    if (agent === "telegram") return state.instrument === null || symbol === state.instrument.main_symbol;
    if (agent === "ict" && state.ictAgent && !state.ictAgent.symbols.includes(symbol)) return false;
    if (isYoutubeAgent(agent) && !youtubeSymbols(state, agent).includes(symbol)) return false;
    if (results === undefined) return true;
    const own = SETUPS[agent] ?? [];
    return results.some((result) => own.includes(result.setup) && passes(result, state.backtest?.gate ?? null));
  });
}

/** Lo mismo como texto, para que la tarjeta solo se vuelva a pintar si cambia la lista. */
export const agentsKey = (state: LiveState): string => agentsFor(state).join(",");
