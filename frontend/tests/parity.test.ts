import { describe, expect, it } from "vitest";
import { barPath } from "@/features/account/lib/dailyChart";
import { agentInfo } from "@/features/agents/lib/agentInfo";
import { autoRuleText, telegramStatus } from "@/features/agents/lib/agentStatus";
import { backtestLines, resultLine } from "@/features/agents/lib/backtestInfo";
import { type Alert, alertText } from "@/features/alerts/lib/alertText";
import { zonesAt } from "@/features/chart/engine/PriceChart";
import { closeSummary } from "@/features/signals/lib/closeGroup";
import { exitText } from "@/features/signals/lib/signalText";
import { Timeline } from "@/shared/chart/timeline";
import { clockText } from "@/shared/lib/format";
import { formatLot } from "@/shared/trading/lot";
import { signalSource } from "@/shared/trading/names";
import { verdictSummary } from "@/shared/trading/verdict";
import { backtest, patternsAgent, signal, telegramView, zonesAgent } from "./builders";
import { loadedState } from "./liveState";
import { BAR_TIMES, PANEL_CALLS, ZONES } from "./references/inputs";
import references from "./references/panel.json";

type Name = keyof typeof PANEL_CALLS;

/** Compara con lo que respondió la página original a las mismas llamadas. */
function same<Args extends unknown[]>(name: Name, ours: (...args: Args) => unknown): void {
  const results = PANEL_CALLS[name].map(({ args }) => ours(...(args as unknown as Args)));
  expect(results).toEqual(references[name]);
}

describe("misma cifra y mismo texto que la página original", () => {
  it("cuenta atrás, lotaje y barras del resultado por día", () => {
    same("clockText", clockText);
    same("formatLot", formatLot);
    same("barPath", barPath);
  });

  it("posición de una hora en la gráfica, también con huecos y fuera de las velas", () => {
    const timeline = new Timeline();
    timeline.reset(
      BAR_TIMES.map((time) => ({ time, open: 1, high: 1, low: 1, close: 1 })),
      900,
    );
    const positions = PANEL_CALLS.timeToLogical.map(({ args: [time = 0] }) => timeline.toLogical(time));
    positions.forEach((position, index) => expect(position).toBeCloseTo(references.timeToLogical[index] ?? Number.NaN, 10));
    same("logicalToTime", (logical: number) => timeline.toTime(logical));
  });

  it("zonas bajo el cursor", () => {
    same("zonesAt", (time: number, price: number) => zonesAt(ZONES, time, 900, price));
  });

  it("origen de una señal, su aviso y cómo sale", () => {
    same("signalSource", signalSource);
    same("alertText", (alert: Alert) => alertText(alert));
    const exits = PANEL_CALLS.exitText.map(({ args: [item], state }) => item && exitText(item, state.closeAtAll));
    expect(exits).toEqual(references.exitText);
  });

  it("resultado de cerrar un grupo", () => same("closeTradesSummary", closeSummary));

  it("veredicto del backtest, corto y completo", () => {
    const empty = { symbol: "EURUSD", setup: "rsi", timeframe: "M30" };
    const summaries = [signal(), empty, { ...empty, setup: "nueva" }].map((of) => verdictSummary(backtest, of));
    expect(summaries).toEqual(references.mcSummary);
    same("mcLine", resultLine);
  });

  it("«¿Es rentable?» de cada agente", () => {
    const timeframes = { patterns: patternsAgent.timeframes, zones: zonesAgent.entry_timeframes };
    const lines = PANEL_CALLS.mcLines.map(({ args: [agent], state }) =>
      backtestLines(agent as Parameters<typeof backtestLines>[0], state.backtest as typeof backtest, timeframes),
    );
    expect(lines).toEqual(references.mcLines);
  });

  it("regla de «Ejecutar solas»", () => same("autoRuleText", autoRuleText));

  it("perfil de los canales de Telegram", () => {
    const [call] = PANEL_CALLS.telegramProfileLines;
    const view = { ...telegramView(), profile: call?.args[0] } as unknown as Parameters<typeof telegramStatus>[0];
    expect(telegramStatus(view).details.slice(-2)).toEqual(references.telegramProfileLines[0]?.filter(Boolean));
  });
});

describe("ventana de cada agente", () => {
  const text = (mode: "simulado" | "operar") =>
    (["patterns", "telegram", "zones", "auto"] as const)
      .flatMap((agent) => agentInfo(agent, loadedState({}, { mode })))
      .filter((section) => !section.title.startsWith("¿Es rentable?")) // el backtest sí usa el historial de MetaTrader
      .flatMap((section) => section.lines)
      .join("\n");

  it("solo nombra MetaTrader al operar", () => {
    expect(text("operar")).toContain("TP de la posición en MetaTrader");
    expect(text("simulado")).not.toContain("en MetaTrader");
  });
});
