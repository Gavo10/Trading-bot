import type { HistoryItem } from "@/shared/api/contract";
import { STORAGE_KEYS, readFields } from "@/shared/lib/storage";
import { type Period, isPatternsTrade, isPeriod, isZonesTrade } from "@/shared/trading/history";
import { AGENT_NAMES, YOUTUBE_AGENTS, type YoutubeAgent } from "@/shared/trading/names";

/** Los agentes de una sola estrategia: lo que abren ellos, o «Ejecutar solas» con su estrategia. */
const singleSetup = (agent: "ict" | YoutubeAgent) => ({
  name: AGENT_NAMES[agent],
  sourceLabel: "Estrategia",
  hasTimeframes: true,
  owns: (row: HistoryItem) => row.opened_by === agent || (row.opened_by === "auto" && row.strategy === agent),
});

/** «Ejecutar solas» no tiene tablero: lo que abre cuenta en el agente de su estrategia. */
export const ANALYZED_AGENTS = {
  patterns: { name: AGENT_NAMES.patterns, sourceLabel: "Estrategia", hasTimeframes: true, owns: isPatternsTrade },
  zones: { name: AGENT_NAMES.zones, sourceLabel: "Estrategia", hasTimeframes: true, owns: isZonesTrade },
  telegram: {
    name: AGENT_NAMES.telegram,
    sourceLabel: "Canal",
    hasTimeframes: false,
    owns: (row: HistoryItem) => row.opened_by === "telegram",
  },
  ict: singleSetup("ict"),
  caja: singleSetup("caja"),
  apertura935: singleSetup("apertura935"),
  rsi_soporte: singleSetup("rsi_soporte"),
  ema_pullback: singleSetup("ema_pullback"),
  ema_pivotes: singleSetup("ema_pivotes"),
} as const;

export type AnalyzedAgent = keyof typeof ANALYZED_AGENTS;
export const FIBONACCI = "fibonacci";
export type AnalysisTab = AnalyzedAgent | typeof FIBONACCI;
export const ANALYSIS_TABS: readonly AnalysisTab[] = ["patterns", "zones", "telegram", "ict", ...YOUTUBE_AGENTS, FIBONACCI];

export const FIB_TIMEFRAMES = ["M15", "M30", "H1"] as const;
export type FibTimeframe = (typeof FIB_TIMEFRAMES)[number];

/** Los filtros de un agente; un texto vacío no filtra. */
export interface AgentFilters {
  period: Period;
  strategy: string;
  tf: string;
  prob: string;
  symbol: string;
}

/** Lo elegido en «Análisis», que se recuerda. */
export interface AnalysisChoice extends AgentFilters {
  agent: AnalysisTab;
  fibTf: FibTimeframe;
}

export function savedChoice(): AnalysisChoice {
  const saved = readFields(STORAGE_KEYS.analysis);
  const text = (key: string) => {
    const value = saved[key];
    return typeof value === "string" ? value : "";
  };
  return {
    agent: ANALYSIS_TABS.find((tab) => tab === saved.agent) ?? "patterns",
    period: isPeriod(saved.period) ? saved.period : "all",
    strategy: text("strategy"),
    tf: text("tf"),
    prob: text("prob"),
    symbol: text("symbol"),
    fibTf: FIB_TIMEFRAMES.find((timeframe) => timeframe === saved.fibTf) ?? "M15",
  };
}

/** Cada agente tiene sus estrategias y símbolos, y cada estrategia, sus temporalidades. */
export function changeChoice(choice: AnalysisChoice, change: Partial<AnalysisChoice>): AnalysisChoice {
  return {
    ...choice,
    ...(change.agent !== undefined && { strategy: "", tf: "", symbol: "" }),
    ...(change.strategy !== undefined && { tf: "" }),
    ...change,
  };
}
