import { describe, expect, it, vi } from "vitest";
import { PriceChart } from "@/features/chart/engine/PriceChart";
import { history } from "./builders";

const library = vi.hoisted(() => ({ resize: [] as (() => void)[], setRange: vi.fn() }));

vi.mock("lightweight-charts", async (original) => {
  const timeScale = {
    subscribeSizeChange: (listener: () => void) => library.resize.push(listener),
    subscribeVisibleLogicalRangeChange: vi.fn(),
    unsubscribeVisibleLogicalRangeChange: vi.fn(),
    setVisibleLogicalRange: library.setRange,
  };
  const series = { applyOptions: vi.fn(), attachPrimitive: vi.fn(), setData: vi.fn() };
  const chart = {
    addSeries: () => series,
    applyOptions: vi.fn(),
    priceScale: () => ({ applyOptions: vi.fn() }),
    subscribeCrosshairMove: vi.fn(),
    timeScale: () => timeScale,
  };
  return { ...(await original<object>()), createChart: () => chart };
});

describe("gráfica cargada con el Panel oculto", () => {
  it("se encuadra una sola vez, al verse", () => {
    const container = document.createElement("div");
    let width = 0;
    Object.defineProperty(container, "clientWidth", { get: () => width });
    const chart = new PriceChart(container, () => [], vi.fn());
    chart.load(history());
    expect(library.setRange).not.toHaveBeenCalled();

    width = 800;
    for (const listener of library.resize) listener();
    for (const listener of library.resize) listener(); // otro cambio de tamaño respeta el zoom
    expect(library.setRange).toHaveBeenCalledTimes(1);
  });
});
