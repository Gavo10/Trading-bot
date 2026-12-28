import { screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cumulative, leadingBlanks, shiftMonth } from "@/features/account/lib/month";
import { draftProblem } from "@/features/orders/lib/manualOrder";
import { update } from "./builders";
import { FakeSocket, button, renderApp } from "./harness";

vi.mock("@/features/chart", () => ({ ChartCard: () => null }));

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const day = (date: string, profit: number, trades = 1) => ({ date, profit, trades });
const week = (dates: string[]) => ({ currency: "USD", days: dates.map((date) => day(date, 0, 0)) });
const month = (days: ReturnType<typeof day>[]) => ({
  all: { currency: "USD", days },
  mobile: { currency: "USD", days },
  telegram: { currency: "USD", days },
  operated: { currency: "USD", days },
});
const december = Array.from({ length: 31 }, (_, k) => day(`2026-12-${String(k + 1).padStart(2, "0")}`, 0, 0));
december[2] = day("2026-12-03", 120.5, 3);
december[9] = day("2026-12-10", -40, 1);

describe("meses del calendario", () => {
  it("cuenta los huecos de la primera semana y cambia de año", () => {
    expect(leadingBlanks({ year: 2026, month: 12 })).toBe(1);  // el 1 de diciembre de 2026 es martes
    expect(shiftMonth({ year: 2026, month: 1 }, -1)).toEqual({ year: 2025, month: 12 });
    expect(shiftMonth({ year: 2025, month: 12 }, 1)).toEqual({ year: 2026, month: 1 });
  });

  it("acumula el resultado hasta hoy", () => {
    expect(cumulative(december, "2026-12-11").map((point) => point.total).slice(-2)).toEqual([80.5, 80.5]);
    expect(cumulative(december, "2026-12-11")).toHaveLength(11);
  });
});

describe("resultado por día", () => {
  it("pinta el mes en curso en verde y rojo y va al mes anterior con la flecha", async () => {
    const { server, user } = renderApp();
    server.month = month(december);
    FakeSocket.last.receive(update({ daily: { ...month([]), all: week(["2026-12-27", "2026-12-28"]) } as never }));
    await waitFor(() => expect(button("Actualizar resultados").disabled).toBe(false));
    await user.click(button("Actualizar resultados"));
    await waitFor(() => expect(server.months).toHaveLength(2));
    const calendar = await screen.findByRole("grid", { name: "Resultado de cada día del mes" });
    const gain = within(calendar).getByTitle(/3 de diciembre: \+120[.,]50 USD · 3 operaciones/);
    expect(gain.className).toContain("gain");
    expect(within(calendar).getByTitle(/10 de diciembre/).className).toContain("loss");
    expect(screen.getByText(/diciembre de 2026/)).toBeDefined();
    expect(button("Mes siguiente").disabled).toBe(true);

    await user.click(button("Mes anterior"));
    await waitFor(() => expect(server.months.at(-1)).toBe("/api/daily/month?year=2026&month=11"));
    expect(screen.getByText(/noviembre de 2026/)).toBeDefined();
    expect(button("Mes siguiente").disabled).toBe(false);

    await user.selectOptions(screen.getByRole("combobox", { name: "Qué trades incluir" }), "telegram");
    expect(server.months).toHaveLength(3);  // cambiar de filtro no vuelve a pedir el mes
    await user.click(button("Líneas"));
    expect(document.querySelector(".daily-line")).not.toBeNull();  // jsdom no mide: el dibujo no se ve aquí
    expect(screen.queryByRole("grid")).toBeNull();
  });
});

describe("abrir una operación a mano", () => {
  it("no deja enviar niveles del lado equivocado", () => {
    expect(draftProblem({ side: "long", lot: "0.01", sl: "2290", tp: "2300" }, 2279)).toMatch(/SL va por debajo/);
    expect(draftProblem({ side: "short", lot: "0.01", sl: "2290", tp: "2300" }, 2279)).toMatch(/TP va por debajo/);
    expect(draftProblem({ side: "short", lot: "0.01", sl: "2290", tp: "2260" }, 2279)).toBeNull();
    expect(draftProblem({ side: "long", lot: "0.01", sl: "", tp: "" }, 2279)).toBeNull();  // los pone el servidor
    expect(draftProblem({ side: "long", lot: "0.01", sl: "", tp: "2270" }, 2279)).toMatch(/TP va por encima/);
  });

  it("sin SL ni TP los deja al servidor", async () => {
    const { server, user } = renderApp();
    const card = screen.getByRole("region", { name: "Abrir operación" });
    await user.click(within(card).getByRole("button", { name: "Abrir compra" }));
    expect(within(card).getByText(/Compra de 0.01 XAUUSD · SL a 40 pips y TP a 1:1,5/)).toBeDefined();
    await user.click(within(card).getByRole("button", { name: "Confirmar" }));
    expect(server.calls).toEqual([
      { method: "POST", url: "/api/positions/open?symbol=XAUUSD", body: { side: "long", lot: 0.01, sl: null, tp: null } },
    ]);
  });

  it("pide confirmar y envía una sola orden con lo escrito", async () => {
    const { server, user } = renderApp();
    const card = screen.getByRole("region", { name: "Abrir operación" });
    const field = (name: string) => within(card).getByRole<HTMLInputElement>("spinbutton", { name });
    expect(within(card).getByText(/0.01 lotes · vacío: SL a 40 pips y TP a 1:1,5/)).toBeDefined();  // lotaje de «Capital»
    await user.click(within(card).getByRole("button", { name: "Venta" }));
    await user.type(field("SL"), "2290");
    await user.type(field("TP"), "2260");
    await user.click(within(card).getByRole("button", { name: "Abrir venta" }));
    expect(server.calls).toEqual([]);
    expect(within(card).getByText(/Venta de 0.01 XAUUSD · SL 2290 · TP 2260/)).toBeDefined();

    await user.click(within(card).getByRole("button", { name: "Confirmar" }));
    expect(server.calls).toEqual([
      { method: "POST", url: "/api/positions/open?symbol=XAUUSD", body: { side: "short", lot: 0.01, sl: 2290, tp: 2260 } },
    ]);
    await server.reply({ body: { ticket: 77, positions: [] } });
    expect(within(card).getByText("Abierta · ticket 77")).toBeDefined();
    expect(field("SL").value).toBe("");
  });
});
