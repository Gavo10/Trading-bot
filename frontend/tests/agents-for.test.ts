import { describe, expect, it } from "vitest";
import { agentsFor } from "@/features/agents/lib/agentsFor";
import type { IctAgent } from "@/shared/api/contract";
import { backtest, result } from "./builders";
import { loadedState } from "./liveState";

const ict: IctAgent = {
  enabled: false,
  gate: "no_perdedora",
  symbols: ["XAUUSD"],
  timeframe: "M1",
  session: [20, 22],
  target_r: 2,
  break_even_r: 1,
};
const gold = [...(backtest.symbols.XAUUSD ?? []), result({ setup: "ict", verdict: "sin confirmar" })];
const withIct = { ict_agent: ict, backtest: { ...backtest, symbols: { ...backtest.symbols, XAUUSD: gold } } };

describe("agentes de cada símbolo", () => {
  it("en el oro salen los que pasan su backtest, Telegram e ICT", () => {
    expect(agentsFor(loadedState(withIct))).toEqual(["patterns", "telegram", "zones", "ict"]);
  });

  it("en otro símbolo no salen Telegram ni ICT, ni los que pierden en su backtest", () => {
    const state = { ...loadedState(withIct), symbolKey: "EURUSD" };
    expect(agentsFor(state)).toEqual([]);  // en EURUSD el pullback no es rentable y el RSI no tiene trades
  });

  it("mientras se calcula el backtest se enseñan los de estrategias", () => {
    const state = { ...loadedState({ ...withIct, backtest: { ...backtest, ready: false } }), symbolKey: "BTCUSD" };
    expect(agentsFor(state)).toEqual(["patterns", "zones", "ema_pivotes"]);
  });

  it("los de YouTube, solo en sus símbolos y si su backtest no pierde", () => {
    const passing = [...gold, result({ setup: "caja", verdict: "sin confirmar" }), result({ setup: "rsi_soporte", verdict: "no rentable" })];
    const state = loadedState({ ...withIct, backtest: { ...backtest, symbols: { ...backtest.symbols, XAUUSD: passing } } });
    expect(agentsFor(state)).toEqual(["patterns", "telegram", "zones", "ict", "caja"]);
    expect(agentsFor({ ...state, symbolKey: "EURUSD" })).toEqual([]);
  });
});
