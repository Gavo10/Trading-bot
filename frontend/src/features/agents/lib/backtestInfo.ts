import type { BacktestView, StrategyResult } from "@/shared/api/contract";
import { percent, plural, signedAmount } from "@/shared/lib/format";
import { type AgentName, PATTERN_SETUPS, ZONE_SETUPS, isYoutubeAgent } from "@/shared/trading/names";
import { VERDICT_ICONS } from "@/shared/trading/verdict";


/** Veredicto, trades, resultado, las dos pruebas, las dos mitades y la peor caída de una estrategia. */
export function resultLine(label: string, result: StrategyResult): string {
  const icon = VERDICT_ICONS[result.verdict];
  if (!result.trades) return `${label}: ${icon} sin trades en ${plural(result.days, "día")} de historial`;
  const [first = 0, second = 0] = result.halves;
  return [
    `${label}: ${icon} ${result.verdict}`,
    `${plural(result.trades, "trade")} en ${plural(result.days, "día")}, ${signedAmount(result.total)}` +
      (result.tp1 === null ? "" : ` (${percent(result.tp1)} llegó a TP1)`),
    `gana en el ${percent(result.p_profit)} de los remuestreos`,
    `el azar iguala o supera en el ${percent(result.p_random)}`,
    `mitades ${signedAmount(first)} / ${signedAmount(second)}`,
    `caída al 95%: ${signedAmount(-(result.dd95 ?? 0))}`,
  ].join(" · ");
}

interface Timeframes {
  patterns: readonly string[];
  zones: readonly string[];
}

/** «¿Es rentable?»: cómo se calcula y el resultado de las estrategias o los canales del agente. */
export function backtestLines(agent: AgentName, view: BacktestView | null, timeframes: Timeframes): string[] {
  if (!view) return ["Calculando… (tarda unos segundos al arrancar y se repite cada 3 horas)."];
  const rows = agent === "telegram" ? view.telegram.map((row) => resultLine(row.name, row)) : botLines(agent, view, timeframes);
  return [
    "Cada estrategia se simula sobre el historial de MetaTrader con las mismas reglas que en vivo y el spread, en " +
      `dólares con el lotaje de su símbolo. Luego, dos pruebas de Monte Carlo: ${view.bootstrap} remuestreos de sus ` +
      `trades (¿en cuántos gana?) y ${view.random_runs} estrategias que entran al azar a la misma hora y con la misma ` +
      "salida (¿la supera el azar?).",
    `Rentable = al menos ${view.min_trades} trades, gana en el ${percent(view.confidence)} de los remuestreos, el azar ` +
      `no la iguala en más del ${percent(1 - view.confidence)} y gana en las dos mitades del historial.` +
      effectText(agent, view),
    ...(rows.length ? rows : ["Sin datos todavía."]),
  ];
}

/** Para qué sirve el veredicto en cada agente. */
function effectText(agent: AgentName, view: BacktestView): string {
  if (agent === "telegram") {
    return view.require_telegram
      ? " Solo opera los canales rentables; las señales de los demás quedan como «No se operó»."
      : " Solo informa: opera todas las señales de todos los canales, sea cual sea su veredicto.";
  }
  if (agent === "patterns") return " Este agente no abre nada: el veredicto de cada señal se ve en su «Detalles».";
  if (view.gate === "no_perdedora") {
    return (
      " No abre solo lo que sale «no rentable» (pierde en promedio) en ese símbolo y temporalidad; eso queda en la " +
      "lista con el motivo, para que decidas tú."
    );
  }
  if (view.gate === "rentable") return " Solo abre solo lo rentable; lo demás queda en la lista con el motivo.";
  return " Es solo informativo: el agente abre también lo que no sale rentable (el veredicto se ve en «Detalles»).";
}

function botLines(agent: Exclude<AgentName, "telegram">, view: BacktestView, timeframes: Timeframes): string[] {
  const all = Object.entries(view.symbols).flatMap(([symbol, results]) =>
    results.map((result) => ({ result, label: `${symbol} ${result.name} ${result.tf}`, symbol })),
  );
  const line = ({ result, symbol }: (typeof all)[number]) =>
    resultLine(`${symbol} · ${result.name} ${result.tf}`, result);
  if (agent === "ict" || isYoutubeAgent(agent)) return all.filter(({ result }) => result.setup === agent).map(line);
  if (agent !== "auto") {
    const setups = agent === "patterns" ? PATTERN_SETUPS : ZONE_SETUPS;
    if (agent !== "patterns" && agent !== "zones") return [];
    return all
      .filter(({ result }) => setups.includes(result.setup) && timeframes[agent].includes(result.tf))
      .map(line);
  }
  const passes = ({ verdict }: StrategyResult) =>
    view.gate === "rentable" ? verdict === "rentable" : view.gate !== "no_perdedora" || verdict !== "no rentable";
  const opened = all.filter(({ result }) => passes(result));
  const rejected = all.filter(({ result }) => !passes(result)).map(({ label }) => label);
  return [
    ...(opened.length ? opened.map(line) : ["Ahora mismo no abriría ninguna estrategia."]),
    `No las abre (${rejected.length} de ${all.length}): ${rejected.join(", ") || "ninguna"}.`,
  ];
}
