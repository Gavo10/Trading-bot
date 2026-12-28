import type { AutoAgent, IctAgent, PatternsAgent, Profile, TelegramView, ZonesAgent } from "@/shared/api/contract";
import { andList, percent, plural } from "@/shared/lib/format";

/** El estado de un agente: `kind` da el color del punto, `text` es corto y `details`, el resto. */
export interface AgentStatus {
  kind: string;
  text: string;
  details: readonly string[];
}

export function patternsStatus(agent: PatternsAgent | null, symbols: string): AgentStatus {
  if (!agent) return { kind: "starting", text: "Conectando…", details: [] };
  return agent.enabled
    ? {
        kind: "connected",
        text: `Activo · ${agent.timeframes.join(", ")}`,
        details: [
          `Pullback, ${agent.rsi_on ? "Reversión RSI y " : ""}Ruptura a favor de la tendencia de su temporalidad, con ` +
            `vela de confirmación, en ${symbols}. Sus posibles trades salen en la lista de cada símbolo: los abres tú ` +
            "o «Ejecutar solas».",
        ],
      }
    : {
        kind: "paused",
        text: "Desactivado · no salen",
        details: [
          "No salen posibles trades de Pullback, RSI ni Ruptura (se quitaron los que nadie abrió), así que «Ejecutar " +
            "solas» tampoco los abre. Las operaciones que ya estaban abiertas siguen igual.",
        ],
      };
}

export function zonesStatus(agent: ZonesAgent | null): AgentStatus {
  if (!agent) return { kind: "starting", text: "Buscando zonas…", details: [] };
  const counts = Object.entries(agent.counts).map(([symbol, count]) => `${symbol}: ${count}`);
  return {
    kind: !agent.ready ? "starting" : agent.enabled ? "connected" : "paused",
    text: agent.ready
      ? `${agent.enabled ? "Activo" : "Desactivado"} · ${plural(agent.count, "zona")}`
      : "Buscando zonas…",
    details: [
      `${agent.count} Order Blocks y FVG vigentes de ${andList(agent.timeframes)} de los últimos ${agent.days} días: ` +
        "en ellos busca entradas.",
      ...(counts.length ? [counts.join(" · ")] : []),
      `Entradas confirmadas en ${andList(agent.entry_timeframes)}, en «Posibles trades».`,
      agent.enabled
        ? "Las abre él solo en MetaTrader."
        : "Márcalo para que las abra él solo; si no, acéptalas tú.",
    ],
  };
}

/** «De 20:00 a 22:00». */
export const sessionText = ([start, end]: readonly number[]): string =>
  `de ${String(start).padStart(2, "0")}:00 a ${String(end).padStart(2, "0")}:00`;

export function ictStatus(agent: IctAgent | null): AgentStatus {
  if (!agent) return { kind: "starting", text: "Conectando…", details: [] };
  if (!agent.symbols.length) {
    return { kind: "paused", text: "Sin oro en la cuenta", details: ["Solo opera el oro, y no está entre los símbolos."] };
  }
  return {
    kind: agent.enabled ? "connected" : "paused",
    text: `${agent.enabled ? "Activo" : "Desactivado"} · ${andList(agent.symbols)} ${agent.timeframe}`,
    details: [
      `Busca una entrada al día en ${andList(agent.symbols)}, ${sessionText(agent.session)} hora de Nueva York, en ` +
        `${agent.timeframe}. Sus señales salen en «Posibles trades».`,
      agent.enabled ? "Las abre él solo en MetaTrader." : "Márcalo para que las abra él solo; si no, acéptalas tú.",
    ],
  };
}

const TELEGRAM_TEXT: Readonly<Record<string, string>> = {
  starting: "Conectando…",
  no_session: "Falta iniciar sesión",
  unconfigured: "Falta configurar en .env",
  error: "Error · reintentando",
};

export function telegramStatus(view: TelegramView | null): AgentStatus {
  if (!view) return { kind: "starting", text: "Conectando…", details: [] };
  const { agent, profile } = view;
  const channels = agent.channels.length;
  const isConnected = agent.status === "connected";
  const isPaused = isConnected && !agent.enabled;
  return {
    kind: isPaused ? "paused" : agent.status,
    text: isPaused
      ? `Desactivado · ${channels} canales`
      : isConnected
        ? `Conectado · ${channels} canal${channels === 1 ? "" : "es"}`
        : (TELEGRAM_TEXT[agent.status] ?? agent.message),
    details: [agent.message, ...agent.channels, ...profileLines(profile)],
  };
}

/** «Del lado del VWAP» -> «del lado del VWAP», sin tocar siglas como OB/FVG o M15. */
function lowerFirst(text: string): string {
  const word = text.split(" ")[0] ?? "";
  const isAcronym = word.length > 1 && word === word.toUpperCase();
  return isAcronym ? text : text.charAt(0).toLowerCase() + text.slice(1);
}

/** En qué parecen basarse las señales de los canales. */
function profileLines(profile: Profile | null): string[] {
  if (!profile?.tp1_rate) return [];
  const style = profile.style.map(
    (trait) => `${lowerFirst(trait.name)} ${percent(trait.telegram)} (al azar ${percent(trait.random)})`,
  );
  return [
    `Sus señales (${profile.matched}): TP1 antes que el SL ${percent(profile.tp1_rate)}; entrando al azar con las ` +
      `mismas distancias, ${percent(profile.random_tp1_rate)}.`,
    style.length ? `Su estilo: ${style.join(" · ")}.` : "Su estilo: nada que las distinga del azar todavía.",
  ];
}

export function autoStatus(agent: AutoAgent | null, symbols: string): AgentStatus {
  if (!agent) return { kind: "starting", text: "Conectando…", details: [] };
  const samples = agent.min_samples ? ` · ${agent.min_samples}+ casos` : "";
  return {
    kind: agent.enabled ? "connected" : "paused",
    text: `${agent.enabled ? "Activo" : "Desactivado"}${samples}.`,
    details: [
      `Abre sola cada señal nueva de ${symbols}, de cualquier estrategia y temporalidad${autoRuleText(agent)}.`,
      "Todas las que lo cumplan, aunque ya haya otras abiertas. Pulsa «Ejecutar solas» para ver qué hace.",
    ],
  };
}

/** Qué abre «Ejecutar solas»: lo que deja pasar el backtest y, si está configurada, una probabilidad mínima. */
export function autoRuleText(agent: Pick<AutoAgent, "gate" | "min_probability" | "min_samples">): string {
  const rules: string[] = [];
  const where = "en ese símbolo y temporalidad según el backtest con Monte Carlo";
  if (agent.gate === "no_perdedora") rules.push(`cuya estrategia no pierda ${where}`);
  if (agent.gate === "rentable") rules.push(`cuya estrategia sea rentable ${where}`);
  if (agent.min_probability !== null) {
    const samples = agent.min_samples ? ` calculada con al menos ${agent.min_samples} casos` : "";
    rules.push(`con probabilidad mayor del ${Math.round(agent.min_probability * 100)} %${samples}`);
  }
  return rules.length ? ` ${rules.join(" y ")}` : "";
}

/** Lo que se enseña al pasar el ratón. */
export const statusTitle = (status: AgentStatus): string => status.details.join("\n");
