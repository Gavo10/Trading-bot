import { describe, expect, it } from "vitest";
import {
  applyMessage,
  applyResponse,
  connectionStatus,
  isRealAccount,
  isShowingOldData,
  selectChart,
  socketClosed,
} from "@/shared/live/state";
import { account, history, openSignal, signal, update } from "./builders";
import { loadedState } from "./liveState";

const bar = { time: 1_797_356_700, open: 1, high: 1, low: 1, close: 1 };

describe("mensajes de /ws", () => {
  it("`update` solo cambia los campos que trae", () => {
    const before = loadedState({ signals: [signal()] });
    const after = applyMessage(before, update({ account: account({ equity: 1 }) }), 2000);
    expect(after.account?.equity).toBe(1);
    expect(after.signals).toBe(before.signals);
    expect(after.backtest).toBe(before.backtest);
  });

  it("conserva el objeto de las señales que no cambiaron", () => {
    const before = loadedState({ signals: [signal(), openSignal({ id: "b" })] });
    const after = applyMessage(before, update({ signals: [signal(), openSignal({ id: "b", live_pnl: 9 })] }), 2000);
    expect(after.signals[0]).toBe(before.signals[0]);
    expect(after.signals[1]).not.toBe(before.signals[1]);
  });

  it("no mezcla símbolos ni temporalidades", () => {
    const state = loadedState();
    const watch = { symbol: "EURUSD", items: [], trends: {} };
    const zones = { symbol: "XAUUSD", timeframe: "H1", days: 10, zones: [] } as never;
    const after = applyMessage(state, update({ watch, zones }), 2000);
    expect(after.watch).toBeNull();
    expect(after.zones).toBeNull();
  });

  it("al cambiar de símbolo olvida lo del anterior; al cambiar de temporalidad, no", () => {
    const state = loadedState({ signals: [signal()] });
    expect(selectChart(state, { timeframe: "H1" }).signals).toBe(state.signals);
    const other = selectChart(state, { symbol: "EURUSD" });
    expect(other.signals).toEqual([]);
    expect(other.lot).toBeNull();
  });

  it("la respuesta de una petición no toca las listas de otro símbolo", () => {
    const state = loadedState();
    expect(applyResponse(state, "EURUSD", { signals: [signal()] }).signals).toEqual([]);
    expect(applyResponse(state, "XAUUSD", { signals: [signal()] }).signals).toHaveLength(1);
  });

  it("tras un corte, `history` borra también lo común", () => {
    const cut = socketClosed(loadedState());
    expect(isShowingOldData(cut)).toBe(true);
    const back = applyMessage(cut, history(), 5000);
    expect(isShowingOldData(back)).toBe(false);
    expect(back.account).toBeNull();
  });
});

describe("estado de la conexión", () => {
  it("en vivo con precios recientes y parado sin ellos", () => {
    const state = applyMessage(loadedState(), update({ bars: [bar] }), 2000);
    expect(connectionStatus(state, 3000)).toBe("live");
    expect(connectionStatus(state, 62_000)).toBe("idle");
    expect(connectionStatus(applyMessage(state, update({ broker_connected: false }), 3000), 3000)).toBe("offline");
  });

  it("mientras no se conoce la cuenta, operar se trata como real", () => {
    const state = loadedState({}, { mode: "operar" });
    expect(isRealAccount(state)).toBe(false);
    expect(isRealAccount({ ...state, account: null })).toBe(true);
    expect(isRealAccount(loadedState({ account: null }))).toBe(false);
  });
});
