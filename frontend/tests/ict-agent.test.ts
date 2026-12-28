import { describe, expect, it } from "vitest";
import { agentInfo, statusOf } from "@/features/agents/lib/agentInfo";
import type { IctAgent, StrategyResult } from "@/shared/api/contract";
import { type LiveState, initialState } from "@/shared/live/state";

const AGENT: IctAgent = {
  enabled: true,
  gate: "no_perdedora",
  symbols: ["XAUUSD"],
  timeframe: "M1",
  session: [20, 22],
  target_r: 2,
  break_even_r: 1,
};

const result = (setup: string, name: string): StrategyResult =>
  ({ setup, name, tf: "M1", verdict: "sin confirmar", trades: 36, days: 104, total: 44.96, halves: [15.85, 29.11] }) as StrategyResult;

const state = (ictAgent: IctAgent | null): LiveState => ({
  ...initialState("XAUUSD", "M15"),
  ictAgent,
  backtest: {
    ready: true,
    gate: "no_perdedora",
    require_telegram: false,
    min_trades: 30,
    confidence: 0.95,
    bootstrap: 2000,
    random_runs: 2000,
    symbols: { XAUUSD: [result("ict", "ICT del oro"), result("pullback", "Pullback en tendencia")] },
    telegram: [],
  },
});

describe("agente ICT del oro", () => {
  it("dice su sesión y si abre solo", () => {
    expect(statusOf("ict", state(AGENT))).toMatchObject({ kind: "connected", text: "Activo · XAUUSD M1" });
    expect(statusOf("ict", state({ ...AGENT, enabled: false })).kind).toBe("paused");
    expect(statusOf("ict", state(null)).kind).toBe("starting");
    expect(statusOf("ict", state(AGENT)).details[0]).toContain("de 20:00 a 22:00 hora de Nueva York");
  });

  it("explica su salida y solo enseña su backtest", () => {
    const sections = agentInfo("ict", state(AGENT));
    const exit = sections.find((section) => section.title === "SL y TP")?.lines.join(" ");
    expect(exit).toContain("TP a 2R y el SL a la entrada (break even) al llegar a 1R");
    const backtest = sections.find((section) => section.title.startsWith("¿Es rentable?"))?.lines ?? [];
    expect(backtest.some((line) => line.startsWith("XAUUSD · ICT del oro M1"))).toBe(true);
    expect(backtest.some((line) => line.includes("Pullback"))).toBe(false);
  });
});
