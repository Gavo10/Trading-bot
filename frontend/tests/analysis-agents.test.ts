import { describe, expect, it } from "vitest";
import { ANALYSIS_TABS, ANALYZED_AGENTS } from "@/features/analysis/lib/choice";
import type { HistoryItem } from "@/shared/api/contract";

const row = (opened_by: string, strategy: string) => ({ opened_by, strategy }) as HistoryItem;

describe("agentes en «Análisis»", () => {
  it("hay un tablero para cada agente, además de Fibonacci", () => {
    expect(ANALYSIS_TABS).toEqual([
      "patterns", "zones", "telegram", "ict", "caja", "apertura935", "rsi_soporte", "ema_pullback", "ema_pivotes", "fibonacci",
    ]);
  });

  it("ICT y los de YouTube cuentan lo que abren ellos y lo de «Ejecutar solas» con su estrategia", () => {
    expect(ANALYZED_AGENTS.caja.owns(row("caja", "caja"))).toBe(true);
    expect(ANALYZED_AGENTS.caja.owns(row("auto", "caja"))).toBe(true);
    expect(ANALYZED_AGENTS.caja.owns(row("auto", "pullback"))).toBe(false);
    expect(ANALYZED_AGENTS.ict.owns(row("ict", "ict"))).toBe(true);
    expect(ANALYZED_AGENTS.ict.owns(row("caja", "caja"))).toBe(false);
    expect(ANALYZED_AGENTS.patterns.owns(row("caja", "caja"))).toBe(false);
  });
});
