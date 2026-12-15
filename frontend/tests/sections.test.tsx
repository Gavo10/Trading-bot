import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AnalysisSection } from "@/features/analysis";
import { HistorySection } from "@/features/history";
import { STORAGE_KEYS, readText, writeText } from "@/shared/lib/storage";
import { signal, update } from "./builders";
import { FakeSocket, button, renderApp, renderConnected } from "./harness";
import { FIBONACCI_RESPONSES, HISTORY, NOW, TRADE_VIEWS } from "./references/inputs";

// Las gráficas dibujan en un canvas, que jsdom no tiene.
vi.mock("@/features/chart", () => ({ ChartCard: () => null }));
vi.mock("@/features/history/hooks/useTradeChart", () => ({ useTradeChart: () => null }));
vi.mock("@/features/analysis/hooks/useImpulseChart", () => ({ useImpulseChart: () => {} }));

const REFRESH_MS = 10_000;
const API = "/api/history";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, now: NOW * 1000 });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const pass = (ms: number) => act(() => vi.advanceTimersByTime(ms));
const rowOf = (position: number) => {
  const row = document.querySelector<HTMLElement>(`tr[data-position="${position}"]`);
  if (!row) throw new Error(`No se ve la operación ${position}`);
  return row;
};
const shownText = () => document.querySelector("main > section:not([hidden]), section")?.textContent ?? "";
const headers = () => [...document.querySelectorAll(".history-table th")].map((header) => header.textContent);

describe("cambiar de sección", () => {
  it("una orden que no se sabe si entró sigue sin poder repetirse al volver al Panel", async () => {
    const { server, user, confirm } = renderApp({ signals: [signal()] });
    await confirm("Aceptar", "Confirmar");
    await user.click(button("Historial"));
    expect(button("Historial").getAttribute("aria-current")).toBe("page");
    expect(screen.queryByRole("button", { name: "Aceptar" })).toBeNull(); // el Panel no se ve

    await server.reply({ status: 504, body: { detail: "Orden enviada, sin respuesta." } }, "/api/signals");
    await user.click(button("Aprendizaje"));
    await user.click(button("Panel"));
    FakeSocket.last.receive(update({ signals: [signal()] }));
    expect(button("Aceptar").disabled).toBe(true);
    expect(screen.getByRole("alert").textContent).toContain("Orden enviada, sin respuesta.");
    expect(server.count("/api/signals")).toBe(1);
  });

  it("la sección se recuerda y cada una pide sus datos solo mientras se ve", async () => {
    writeText(STORAGE_KEYS.view, "history");
    const { server, user } = renderApp();
    expect(server.count(API)).toBe(1);
    await server.reply({ body: HISTORY }, API);
    pass(REFRESH_MS);
    expect(server.count(API)).toBe(2);

    await user.click(button("Panel"));
    expect(readText(STORAGE_KEYS.view)).toBe("panel");
    pass(6 * REFRESH_MS);
    expect(server.count(API)).toBe(2);

    await user.click(button("Historial"));
    expect(server.count(API)).toBe(3);
    expect(rowOf(101)).toBeDefined(); // lo de antes sigue ahí mientras llega lo nuevo
  });

  it("el símbolo y la temporalidad solo salen en el Panel, y ya no hay enlace a otra interfaz", async () => {
    const { user } = renderApp();
    expect(button("M30")).toBeDefined();
    await user.click(button("Aprendizaje"));
    expect(screen.queryByRole("button", { name: "M30" })).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
  });
});

describe("historial", () => {
  async function open(filters?: object) {
    if (filters) writeText(STORAGE_KEYS.historyFilters, JSON.stringify(filters));
    const connected = renderConnected(<HistorySection isActive />);
    await connected.server.reply({ body: HISTORY }, API);
    return connected;
  }

  it("los filtros y la hora elegidos se recuerdan", async () => {
    const { user } = await open();
    await user.selectOptions(screen.getByLabelText("Instrumento"), "EURUSD");
    await user.click(button("Local (CDMX)"));
    expect(document.querySelectorAll(".history-table tbody tr")).toHaveLength(3);
    expect(JSON.parse(readText(STORAGE_KEYS.historyFilters) ?? "")).toMatchObject({ symbol: "EURUSD", clock: "local" });
    expect(shownText()).toContain("Horas de Ciudad de México");
  });

  it("las columnas se quitan y se recuerdan, pero siempre queda una", async () => {
    writeText(STORAGE_KEYS.historyColumns, JSON.stringify(["sl", "tp", "no existe"]));
    const { user } = await open();
    expect(headers()).not.toContain("SL");
    await user.click(button(/^Columnas/));
    expect(button(/^Columnas/).textContent).toContain("2 ocultas");
    for (const box of screen.getAllByRole<HTMLInputElement>("checkbox", { checked: true })) fireEvent.click(box);
    expect(headers()).toEqual(["Cerrada por"]);
    expect(screen.getByRole<HTMLInputElement>("checkbox", { name: "Cerrada por" }).disabled).toBe(true);
    expect(JSON.parse(readText(STORAGE_KEYS.historyColumns) ?? "")).toContain("profit");
    await user.click(button("Mostrar todas"));
    expect(headers()).toHaveLength(13);
  });

  it("simulado: no dice que sea de MetaTrader ni que cuente comisiones", async () => {
    await open();
    fireEvent.click(rowOf(102));
    expect(screen.getByRole("heading", { level: 2 }).textContent).toBe("Historial de las operaciones simuladas");
    expect(shownText()).toContain("El resultado es simulado, sin comisión ni swap.");
    expect(shownText()).not.toMatch(/incluye comisión|en MetaTrader\b/);
    expect(document.querySelector<HTMLElement>(".trade-result")?.title).toBe("Resultado simulado, sin comisión ni swap");
  });

  it("si falla, lo dice, apaga lo que se ve y sigue intentándolo", async () => {
    const { server } = await open();
    pass(REFRESH_MS);
    await server.fail(API);
    expect(shownText()).toContain("Lo que se ve es de las");
    expect(document.querySelector(".old-rows")).not.toBeNull();
    pass(REFRESH_MS);
    await server.reply({ body: HISTORY }, API);
    expect(document.querySelector(".old-rows")).toBeNull();
  });

  it("una respuesta que llega tarde no pisa a otra más nueva", async () => {
    const { server } = await open();
    pass(REFRESH_MS); // esta tarda más que la siguiente
    pass(REFRESH_MS);
    await server.replyLast({ body: { ...HISTORY, rows: HISTORY.rows.slice(0, 5) } }, API);
    await server.reply({ body: { ...HISTORY, rows: HISTORY.rows.slice(0, 1) } }, API);
    expect(document.querySelectorAll(".history-table tbody tr")).toHaveLength(5);
  });

  it("al elegir otra operación, las velas de la anterior que llegan tarde no valen", async () => {
    const { server } = await open();
    fireEvent.click(rowOf(102));
    fireEvent.click(rowOf(103));
    const [, first, second] = TRADE_VIEWS;
    await server.replyLast({ body: second.response }, "/api/trade-bars");
    await server.reply({ body: first.response }, "/api/trade-bars");
    expect(screen.getByRole("button", { name: "H1", pressed: true })).toBeDefined();
    expect(screen.getByRole("heading", { level: 3 }).textContent).toContain("Venta");
    expect(server.calls.at(-1)?.url).toContain("symbol=XAUUSD");
  });

  it("con el teclado: Intro la enseña, las flechas pasan a la de al lado y Esc la cierra", async () => {
    const { user } = await open();
    rowOf(101).focus();
    await user.keyboard("{Enter}");
    expect(rowOf(101).getAttribute("aria-current")).toBe("true");
    await user.keyboard("{ArrowDown}");
    expect(rowOf(102).getAttribute("aria-current")).toBe("true");
    await user.keyboard("{Escape}");
    expect(document.querySelector(".trade-panel")).toBeNull();
    expect(document.activeElement).toBe(rowOf(102));
  });
});

describe("análisis", () => {
  it("un grupo filtra por él y otra vez lo quita", async () => {
    const { server, user } = renderConnected(<AnalysisSection isActive />);
    await server.reply({ body: HISTORY }, API);
    await user.click(button("RSI · H1"));
    expect(screen.getByLabelText<HTMLSelectElement>("Estrategia").value).toBe("rsi");
    expect(shownText()).toContain("1 operación cerrada con estos filtros (3 en total)");
    await user.click(button("RSI · H1"));
    expect(shownText()).toContain("3 operaciones cerradas.");
  });

  it("simulado: no dice que el resultado sea real", async () => {
    const { server } = renderConnected(<AnalysisSection isActive />);
    await server.reply({ body: HISTORY }, API);
    expect(shownText()).toContain("resultado de las operaciones simuladas");
    expect(shownText()).not.toMatch(/\breal\b/);
  });

  it("Fibonacci: al cambiar de temporalidad no se ven los datos de la otra, ni si llegan tarde", async () => {
    writeText(STORAGE_KEYS.analysis, JSON.stringify({ agent: "fibonacci", fibTf: "M15" }));
    const { server, user } = renderConnected(<AnalysisSection isActive />);
    await user.click(button("H1"));
    expect(server.calls.map(({ url }) => url)).toEqual(["/api/fibonacci?timeframe=M15", "/api/fibonacci?timeframe=H1"]);
    const [response] = FIBONACCI_RESPONSES;
    await server.replyLast({ body: { ...response, timeframe: "H1" } }, "/api/fibonacci");
    await server.reply({ body: response }, "/api/fibonacci");
    expect(shownText()).toContain("XAUUSD · H1.");
    await user.click(button("M30"));
    expect(shownText()).not.toContain("XAUUSD · H1.");
    expect(server.count(API)).toBe(0); // el historial solo lo usan los agentes
  });
});

describe("aprendizaje", () => {
  const step = () => document.querySelector(".lesson-steps [aria-current=step]")?.textContent;
  const open = () => renderApp();

  it("empieza sola, avanza con el tiempo de cada paso y al final se puede repetir", async () => {
    const { user } = open();
    await user.click(button("Aprendizaje"));
    expect(button("⏸ Pausar")).toBeDefined();
    for (let position = 1; position < 5; position += 1) {
      expect(step()).toBe(String(position));
      const duration = document.querySelector<HTMLElement>(".lesson-progress span")?.style.animationDuration ?? "";
      pass(Number.parseFloat(duration) + 1);
    }
    expect(step()).toBe("5");
    pass(60_000);
    await user.click(button("↺ Repetir"));
    expect(step()).toBe("1");
    expect(document.querySelector(".lesson-svg.instant")).toBeNull();
  });

  it("anterior, siguiente y los pasos; en los extremos se apagan", async () => {
    const { user } = open();
    await user.click(button("Aprendizaje"));
    expect(button("◀ Anterior").disabled).toBe(true);
    await user.click(button("Siguiente ▶"));
    await user.click(button("◀ Anterior"));
    expect(step()).toBe("1");
    await user.click(button(/^Paso 5:/));
    expect(button("Siguiente ▶").disabled).toBe(true);
  });

  it("se pausa al cambiar de sección y sigue donde estaba", async () => {
    const { user } = open();
    await user.click(button("Aprendizaje"));
    await user.click(button("Siguiente ▶"));
    await user.click(button("Panel"));
    pass(300_000);
    await user.click(button("Aprendizaje"));
    expect(step()).toBe("2");
    expect(button("▶ Reproducir")).toBeDefined();
  });

  it("la lección se recuerda", async () => {
    const { user } = open();
    await user.click(button("Aprendizaje"));
    await user.click(button("Monte Carlo"));
    expect(readText(STORAGE_KEYS.lesson)).toBe("montecarlo");
    expect(button("Monte Carlo").getAttribute("aria-pressed")).toBe("true");
  });

  it("con el movimiento reducido no se reproduce sola ni retrasa lo que aparece", async () => {
    const { user } = open();
    vi.stubGlobal("matchMedia", () => Object.assign(new EventTarget(), { matches: true }));
    await user.click(button("Aprendizaje"));
    expect(button("▶ Reproducir")).toBeDefined();
    await user.click(button("Siguiente ▶"));
    await waitFor(() => expect(document.querySelectorAll(".lesson-svg > .on").length).toBeGreaterThan(0));
    const delays = [...document.querySelectorAll<HTMLElement>(".lesson-svg > *")].map((node) => node.style.transitionDelay);
    expect(new Set(delays)).toEqual(new Set(["0ms"]));
  });
});
