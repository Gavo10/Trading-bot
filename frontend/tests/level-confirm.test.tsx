import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LevelConfirm } from "@/features/chart/components/LevelConfirm";
import type { PendingLevel, PriceChart } from "@/features/chart/engine/PriceChart";
import { createStore } from "@/shared/lib/store";

function fakeChart() {
  const pending = createStore<PendingLevel | null>(null);
  const chart = { pending, digits: 2, confirmLevel: vi.fn(async () => {}), cancelLevel: vi.fn() };
  render(<LevelConfirm chart={chart as unknown as PriceChart} />);
  return chart;
}

const dropped: PendingLevel = { id: "a", level: "tp", name: "TP3", price: 2300.8, from: 2291.3, isSending: false };

describe("SL o TP soltado en la gráfica", () => {
  it("no envía nada hasta pulsar Confirmar", async () => {
    const chart = fakeChart();
    expect(screen.queryByRole("group")).toBeNull();
    act(() => chart.pending.set(dropped));
    expect(screen.getByRole("group", { name: "Nuevo TP3" }).textContent).toContain("Nuevo TP3: 2300.80 (antes 2291.30)");
    expect(chart.confirmLevel).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    expect(chart.confirmLevel).toHaveBeenCalledOnce();
  });

  it("Cancelar o Escape lo descartan; mientras se envía no se puede tocar", async () => {
    const chart = fakeChart();
    act(() => chart.pending.set(dropped));
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    await userEvent.keyboard("{Escape}");
    expect(chart.cancelLevel).toHaveBeenCalledTimes(2);
    act(() => chart.pending.set({ ...dropped, isSending: true }));
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Enviando…" }).disabled).toBe(true);
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Cancelar" }).disabled).toBe(true);
  });
});
