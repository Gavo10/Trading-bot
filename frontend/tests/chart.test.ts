import { beforeEach, describe, expect, it } from "vitest";
import { BoxSpans, moveEdge } from "@/features/chart/engine/boxSpans";
import { zonesAt } from "@/features/chart/engine/PriceChart";
import { Timeline } from "@/features/chart/engine/timeline";
import { secondsToClose } from "@/features/chart/lib/countdown";
import { watchRows } from "@/features/chart/lib/watch";
import type { PublicZone, WatchItem } from "@/shared/api/contract";
import { chartTrades } from "@/shared/trading/trades";
import { openSignal, position, signal, telegramTrade } from "./builders";
import { legacy } from "./legacy";

const STEP = 900;
const bars = Array.from({ length: 10 }, (_, index) => ({ time: index * STEP, open: 1, high: 1, low: 1, close: 1 }));

describe("operaciones en la gráfica", () => {
  it("una del bot dura 12 velas suyas y lleva los TP que faltan hasta donde se cierra", () => {
    const [trade] = chartTrades({ signals: [openSignal({ stage: 1 }), signal()], positions: [], telegram: [] }, STEP);
    expect(trade).toMatchObject({ start: 1_797_357_600, end: 1_797_357_600 + 12 * STEP, tpName: "TP3" });
    expect(trade?.targets).toEqual([{ name: "TP2", price: 2291.77 }]);
    const [early] = chartTrades({ signals: [openSignal({ close_at: 1 })], positions: [], telegram: [] }, STEP);
    expect(early).toMatchObject({ tpName: "TP1", targets: [] });
  });

  it("las de fuera y las de Telegram empiezan con su vela; las que esperan no se dibujan", () => {
    const telegram = [telegramTrade(), telegramTrade({ id: "w", status: "waiting" })];
    const trades = chartTrades({ signals: [], positions: [position({ sl: 0 })], telegram }, STEP);
    expect(trades).toHaveLength(2);
    expect(trades.every((trade) => trade.start % STEP === 0 && trade.end === trade.start + 1800)).toBe(true);
    expect(trades[0]?.sl).toBeNull();
  });
});

describe("recuadros", () => {
  beforeEach(() => localStorage.clear());

  it("un borde nunca deja menos de una vela", () => {
    const timeline = new Timeline();
    timeline.reset(bars, STEP);
    const span = { start: 2 * STEP, end: 5 * STEP };
    expect(moveEdge(span, "end", 7, timeline)).toEqual({ start: 2 * STEP, end: 7 * STEP });
    expect(moveEdge(span, "end", 0, timeline)).toEqual({ start: 2 * STEP, end: 3 * STEP });
    expect(moveEdge(span, "start", 9, timeline)).toEqual({ start: 4 * STEP, end: 5 * STEP });
  });

  it("se recuerdan 7 días", () => {
    const spans = new BoxSpans();
    spans.set("a", { start: 1, end: 2 });
    spans.save();
    const trade = { id: "a", start: 5, end: 6 };
    expect(new BoxSpans().of(trade)).toMatchObject({ start: 1, end: 2 });
    expect(new BoxSpans(Date.now() + 8 * 86_400_000).of(trade)).toBe(trade);
  });
});

describe("capas", () => {
  it("zonas bajo el cursor, como la interfaz anterior", () => {
    const zone = (changes: Partial<PublicZone>) => ({ kind: "ob", start: 0, end: null, bottom: 10, top: 20, ...changes }) as PublicZone;
    const zones = [zone({}), zone({ end: 2 * STEP }), zone({ start: 5 * STEP }), zone({ bottom: 18 })];
    const state = { timeframe: "M15" };
    const old = legacy<(time: number, price: number) => PublicZone[]>(["TIMEFRAME_SECONDS", "zonesAt"], state, {
      visibleZones: () => zones,
    });
    for (const [time, price] of [[STEP, 15], [3 * STEP, 19], [5 * STEP, 20], [5 * STEP, 21]] as const) {
      expect(zonesAt(zones, time, STEP, price)).toEqual(old(time, price));
    }
  });

  it("cuenta atrás con la hora del broker: H4 no cierra con la UTC", () => {
    const now = Date.UTC(2026, 0, 5, 9, 59, 30);
    expect(secondsToClose(now, 900, 2)).toBe(30);
    expect(secondsToClose(now, 14_400, 2)).toBe(30);
    expect(secondsToClose(now, 14_400, 0)).toBe(2 * 3600 + 30);
  });

  it("qué esperan: una fila por patrón que espera y una por motivo con los que no", () => {
    const item = (changes: Partial<WatchItem>) =>
      ({ agent: "patterns", setup: "rsi", name: "RSI", tf: "M15", side: "long", wait: false, level: null, text: "t", short: "M15 bajista", ...changes }) as WatchItem;
    const rows = watchRows([
      item({}),
      item({ name: "Ruptura" }),
      item({ side: "short", wait: true, short: "sube a 60" }),
      item({ side: "short", name: "Ruptura", short: "sin rango" }),
    ]);
    expect(rows.map(({ side, name, text }) => [side, name, text])).toEqual([
      ["long", "Compras", "no: M15 bajista"],
      ["short", "RSI", "sube a 60"],
      ["short", "Ruptura", "no: sin rango"],
    ]);
  });
});
