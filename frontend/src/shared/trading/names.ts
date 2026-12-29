import type { SignalItem } from "../api/contract";

/** Los agentes de las estrategias de YouTube: cada uno se llama como su estrategia. */
export type YoutubeAgent = "caja" | "apertura935" | "rsi_soporte" | "ema_pullback" | "ema_pivotes";
export const YOUTUBE_AGENTS: readonly YoutubeAgent[] = ["caja", "apertura935", "rsi_soporte", "ema_pullback", "ema_pivotes"];
export const isYoutubeAgent = (agent: string): agent is YoutubeAgent => (YOUTUBE_AGENTS as readonly string[]).includes(agent);

export type AgentName = "patterns" | "telegram" | "zones" | "ict" | YoutubeAgent | "auto";
export const AGENT_NAMES: Readonly<Record<AgentName, string>> = {
  patterns: "Pullback · RSI · Ruptura",
  telegram: "Telegram · FX Kings",
  zones: "Order Blocks + FVG",
  ict: "ICT del oro",
  caja: "La Caja de las 9:30",
  apertura935: "Scalping de las 9:35",
  rsi_soporte: "RSI con soporte",
  ema_pullback: "EMA 50 y pullback",
  ema_pivotes: "EMA 50 y pivotes",
  auto: "Ejecutar solas",
};
export const agentLabel = (agent: string | null): string | null =>
  agent !== null && agent in AGENT_NAMES ? AGENT_NAMES[agent as AgentName] : null;

/** Las estrategias de cada agente. */
export const PATTERN_SETUPS: readonly string[] = ["pullback", "rsi", "breakout"];
export const ZONE_SETUPS: readonly string[] = ["ob", "fvg"];

export const SIDE_ARROW = { long: "▲", short: "▼" } as const;
export const ZONE_LABELS = { ob: "OB", fvg: "FVG" } as const;

const STRATEGY_NAMES: Readonly<Record<string, string>> = {
  pullback: "Pullback",
  rsi: "RSI",
  breakout: "Ruptura",
  ict: "ICT",
  caja: "Caja 9:30",
  apertura935: "Scalping 9:35",
  rsi_soporte: "RSI + soporte",
  ema_pullback: "EMA 50 pullback",
  ema_pivotes: "EMA 50 + pivotes",
};
const CONFIRM_SHORT: Readonly<Record<string, string>> = {
  "envolvente alcista": "envolvente",
  "envolvente bajista": "envolvente",
  martillo: "martillo",
  "estrella fugaz": "estrella fugaz",
};

/** «RSI · M15 · martillo», «OB H1 · M15»: las listas mezclan temporalidades, así que siempre lleva la suya. */
export function signalSource(
  signal: Pick<SignalItem, "zone" | "setup" | "setup_name" | "confirm" | "timeframe">,
): string {
  const name = signal.zone
    ? `${ZONE_LABELS[signal.zone.kind]} ${signal.zone.tf}`
    : (STRATEGY_NAMES[signal.setup] ?? signal.setup_name);
  const confirm = signal.confirm === null ? undefined : CONFIRM_SHORT[signal.confirm];
  return [name, signal.timeframe, confirm].filter(Boolean).join(" · ");
}

/** «FX KINGS - PULSE» -> «PULSE» */
export const channelShort = (name: string): string =>
  name
    .replace(/^FX KINGS\s*-\s*/i, "")
    .replace(/[^\p{L}\p{N}\s-]/gu, "")
    .trim();
