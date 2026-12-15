import { describe, expect, it } from "vitest";
import { barPath } from "@/features/account/lib/dailyChart";
import { agentInfo } from "@/features/agents/lib/agentInfo";
import { autoRuleText, telegramStatus } from "@/features/agents/lib/agentStatus";
import { backtestLines, resultLine } from "@/features/agents/lib/backtestInfo";
import { type Alert, alertText } from "@/features/alerts/lib/alertText";
import { Timeline } from "@/features/chart/engine/timeline";
import { closeSummary } from "@/features/signals/lib/closeGroup";
import { exitText } from "@/features/signals/lib/signalText";
import type { BacktestView, CloseTradesResponse, LotResponse, SignalItem } from "@/shared/api/contract";
import { clockText } from "@/shared/lib/format";
import { formatLot } from "@/shared/trading/lot";
import { signalSource } from "@/shared/trading/names";
import { verdictSummary } from "@/shared/trading/verdict";
import { backtest, loadedState, patternsAgent, result, signal, telegramTrade, telegramView, zonesAgent } from "./builders";
import { legacy } from "./legacy";

const SOURCE = ["ZONE_LABELS", "STRATEGY_NAMES", "CONFIRM_SHORT", "signalSource"];
const MONTE_CARLO = ["signedAmount", "MC_ICONS", "pctText", "plural"];

describe("misma cifra y mismo texto que la interfaz anterior", () => {
  it("cuenta atrás", () => {
    const old = legacy<(seconds: number) => string>(["clockText"]);
    for (const seconds of [0, 9, 60, 754, 3600, 14_399]) expect(clockText(seconds)).toBe(old(seconds));
  });

  it("lotaje", () => {
    const old = legacy<(config: LotResponse) => string>(["formatLot"]);
    for (const [lot, step] of [[0.1, 0.01], [2, 1], [0.005, 0.001]] as const) {
      const config = { symbol: "XAUUSD", lot, step, min: step, max: 50 };
      expect(formatLot(config)).toBe(old(config));
    }
  });

  it("barras del resultado por día", () => {
    const old = legacy<(x: number, width: number, y0: number, y1: number, r: number) => string>(["barPath"]);
    for (const tip of [10, 78, 82, 120]) expect(barPath(5, 40, 80, tip)).toBe(old(5, 40, 80, tip, 4));
  });

  it("posición de una hora en la gráfica, también con huecos y fuera de las velas", () => {
    const times = [900, 1800, 2700, 9000, 9900];
    const old = (name: string) =>
      legacy<(value: number) => number>(["TIMEFRAME_SECONDS", name], { timeframe: "M15" }, { barTimes: times });
    const timeline = new Timeline();
    timeline.reset(
      times.map((time) => ({ time, open: 1, high: 1, low: 1, close: 1 })),
      900,
    );
    for (const time of [0, 900, 1500, 2700, 5000, 9900, 12_000]) {
      expect(timeline.toLogical(time)).toBeCloseTo(old("timeToLogical")(time), 10);
    }
    for (const logical of [-3, 0, 2, 4, 7]) expect(timeline.toTime(logical)).toBe(old("logicalToTime")(logical));
  });

  it("origen de una señal", () => {
    const old = legacy<(item: SignalItem) => string>(SOURCE);
    const zone = { tf: "H1", kind: "fvg", start: 1, bottom: 1, top: 2 } as const;
    for (const item of [signal(), signal({ setup: "rsi", confirm: "envolvente alcista" }), signal({ zone, confirm: null })]) {
      expect(signalSource(item)).toBe(old(item));
    }
  });

  it("salida de una señal, con y sin el botón TP de su símbolo", () => {
    const choices: Record<string, number>[] = [{}, { XAUUSD: 1 }, { XAUUSD: 2 }, { XAUUSD: 3 }];
    for (const closeAtAll of choices) {
      const old = legacy<(item: SignalItem) => string>(["exitText"], { closeAtAll });
      for (const item of [signal(), signal({ status: "accepted", close_at: 2 }), signal({ status: "accepted", close_at: 1 })]) {
        expect(exitText(item, closeAtAll)).toBe(old(item));
      }
    }
  });

  it("avisos de otros símbolos", () => {
    const old = legacy<(alert: Alert) => unknown>([...SOURCE.slice(0, 3), "AGENT_NAMES", "channelShort", "signalSource", "alertText"]);
    const common = { ttl: 30, digits: 5 };
    const alerts = [
      { ...signal({ symbol: "EURUSD" }), ...common, kind: "signal" },
      { ...signal({ status: "accepted", agent: "auto" }), ...common, kind: "signal" },
      { ...signal({ status: "accepted", agent: null }), ...common, kind: "signal" },
      { ...telegramTrade(), ...common, symbol: "XAUUSD", kind: "telegram" },
      { ...telegramTrade({ status: "waiting", entry: null }), ...common, symbol: "XAUUSD", kind: "telegram" },
    ] as Alert[];
    for (const alert of alerts) expect(alertText(alert)).toEqual(old(alert));
  });

  it("resultado de cerrar un grupo", () => {
    const old = legacy<(body: object, which: string, symbol: string) => string>([
      "signedAmount",
      "CLOSE_GROUPS",
      "closeTradesSummary",
    ]);
    const body = (changes: Partial<CloseTradesResponse>) =>
      ({ closed: 0, gone: 0, pnl: 0, errors: [], ...changes }) as CloseTradesResponse;
    const errors = [{ tickets: [1, 2], message: "mercado cerrado" }];
    for (const item of [
      body({}),
      body({ closed: 1, pnl: 2.5 }),
      body({ closed: 3, pnl: -4, gone: 1 }),
      body({ gone: 2, errors }),
    ]) {
      for (const which of ["all", "loss"] as const) {
        expect(closeSummary(item, which, "XAUUSD")).toBe(old(item, which, "XAUUSD"));
      }
    }
  });

  it("veredicto del backtest, corto y completo", () => {
    const short = legacy<(row: unknown) => string>([...MONTE_CARLO, "mcSummary"], { backtest });
    const long = legacy<(label: string, row: unknown) => string>([...MONTE_CARLO, "mcLine"]);
    const of = { symbol: "EURUSD", setup: "rsi", timeframe: "M30" };
    expect(verdictSummary(backtest, of)).toBe(short(result({ trades: 0 })));
    expect(verdictSummary(backtest, { ...of, setup: "nueva" })).toBe(short(null));
    expect(verdictSummary(backtest, signal())).toBe(short(result()));
    for (const row of [result(), result({ trades: 0, days: 1 }), result({ tp1: null, total: -3 })]) {
      expect(resultLine("Fila", row)).toBe(long("Fila", row));
    }
  });

  it("«¿Es rentable?» de cada agente", () => {
    for (const gate of ["no_perdedora", "rentable", null] as const) {
      const view = { ...backtest, gate } as BacktestView;
      const state = { backtest: view, patternsAgent, zonesAgent };
      for (const agent of ["patterns", "telegram", "zones", "auto"] as const) {
        const names = [...MONTE_CARLO, "PATTERN_TFS", "ZONE_ENTRY_TFS", "patternTfs", "PATTERN_SETUPS", "ZONE_SETUPS", "mcLine", "gateText", "mcLines"];
        const old = legacy<(name: string) => string[]>(names, state)(agent);
        const timeframes = { patterns: patternsAgent.timeframes, zones: zonesAgent.entry_timeframes };
        expect(backtestLines(agent, view, timeframes)).toEqual(old);
      }
    }
  });

  it("regla de «Ejecutar solas»", () => {
    const old = legacy<(view: object) => string>(["minSamplesText", "autoRuleText"]);
    for (const gate of ["no_perdedora", "rentable", null] as const) {
      for (const [min_probability, min_samples] of [[null, 0], [0.5, 0], [0.55, 30]] as const) {
        const rule = { gate, min_probability, min_samples };
        expect(autoRuleText(rule)).toBe(old(rule));
      }
    }
  });

  it("perfil de los canales de Telegram", () => {
    const trait = { key: "zona", name: "Junto a una zona OB/FVG", more: true, telegram: 0.483, random: 0.352 };
    const profile = { signals: 121, matched: 120, traits: [], style: [trait], tp1_rate: 0.624, tp1_known: 117, random_tp1_rate: 0.655 };
    const old = legacy<(view: object) => string[]>(["lowerFirst", "telegramProfileLines"])(profile).filter(Boolean);
    const view = { ...telegramView(), profile } as unknown as Parameters<typeof telegramStatus>[0];
    expect(telegramStatus(view).details.slice(-2)).toEqual(old);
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
