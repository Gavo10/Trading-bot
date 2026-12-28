import { act, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { account, history, openSignal, position, signal, telegramTrade, telegramView, update } from "./builders";
import { FakeSocket, button, renderApp } from "./harness";
import type { MoveLevel } from "@/shared/trading/trades";

// La gráfica dibuja en un canvas, que jsdom no tiene. Se guarda cómo envía el SL o el TP arrastrado.
const chart = vi.hoisted(() => ({ moveLevel: null as MoveLevel | null }));
vi.mock("@/features/chart", () => ({
  ChartCard: ({ onMoveLevel }: { onMoveLevel: MoveLevel }) => {
    chart.moveLevel = onMoveLevel;
    return null;
  },
}));

/** Lo que haría confirmar en la gráfica los niveles soltados. */
function drop(id: string, levels: { sl?: number; tp?: number }): Promise<boolean> {
  let sent: Promise<boolean> = Promise.resolve(false);
  act(() => {
    sent = chart.moveLevel?.(id, levels) ?? sent;
  });
  return sent;
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const alertTexts = () => screen.queryAllByRole("alert").map((element) => element.textContent);

describe("aceptar una señal", () => {
  it("pide un segundo clic, envía una sola petición y apaga el botón mientras tanto", async () => {
    const { server, user } = renderApp({ signals: [signal()] });
    await user.click(button("Aceptar"));
    expect(server.calls).toHaveLength(0);

    act(() => vi.advanceTimersByTime(500));
    await user.dblClick(button("Confirmar"));
    expect(server.calls).toEqual([
      { method: "POST", url: "/api/signals/XAUUSD-1/accept?symbol=XAUUSD", body: undefined },
    ]);
    expect(button("Enviando…").disabled).toBe(true);
    expect(button("Rechazar").disabled).toBe(true);

    await server.reply({ body: { signals: [openSignal()], positions: [] } });
    expect(screen.queryByRole("button", { name: "Aceptar" })).toBeNull();
    expect(button("Cerrar").disabled).toBe(false);
  });

  it("un doble clic no confirma, y la confirmación caduca", async () => {
    const { server, user } = renderApp({ signals: [signal()] });
    await user.dblClick(button("Aceptar"));
    expect(button("Confirmar")).toBeDefined();
    act(() => vi.advanceTimersByTime(5100));
    expect(button("Aceptar")).toBeDefined();
    expect(server.calls).toHaveLength(0);
  });

  it("504: enseña el mensaje y no deja repetirla ni rechazarla", async () => {
    const { server, confirm } = renderApp({ signals: [signal()] });
    await confirm("Aceptar", "Confirmar");
    await server.reply({ status: 504, body: { detail: "Orden enviada, sin respuesta: compruébalo." } });
    expect(alertTexts()).toEqual([expect.stringContaining("Orden enviada, sin respuesta: compruébalo.")]);
    expect(button("Aceptar").disabled).toBe(true);
    expect(button("Rechazar").disabled).toBe(true);

    act(() => vi.advanceTimersByTime(60_000));
    FakeSocket.last.receive(update({ signals: [signal()] }));
    expect(button("Aceptar").disabled).toBe(true);
    expect(server.calls).toHaveLength(1);
  });

  it.each([
    ["sin respuesta", null],
    ["fallo inesperado del servidor", 500],
  ])("%s: tampoco se sabe si entró, hasta que el usuario lo comprueba", async (_, status) => {
    const { server, user, confirm } = renderApp({ signals: [signal()] });
    await confirm("Aceptar", "Confirmar");
    await (status === null ? server.fail() : server.reply({ status }));
    expect(button("Aceptar").disabled).toBe(true);
    await user.click(button("Ya lo comprobé"));
    expect(button("Aceptar").disabled).toBe(false);
    expect(server.calls).toHaveLength(1);
  });

  it("503: no se envió nada y se puede volver a intentar, pero no sola", async () => {
    const { server, confirm } = renderApp({ signals: [signal()] });
    await confirm("Aceptar", "Confirmar");
    await server.reply({ status: 503, body: { detail: "MetaTrader no responde: no se envió nada." } });
    expect(alertTexts()).toEqual([expect.stringContaining("no se envió nada")]);
    expect(button("Aceptar").disabled).toBe(false);
    act(() => vi.advanceTimersByTime(60_000));
    expect(server.calls).toHaveLength(1);
  });

  it("en duda: no se puede aceptar ni rechazar y enseña su nota", async () => {
    const note = "Orden enviada: falta que MetaTrader confirme si entró.";
    const { server, user } = renderApp({ signals: [signal({ in_doubt: true, note })] });
    expect(screen.getByText(note)).toBeDefined();
    expect(button("Aceptar").disabled).toBe(true);
    expect(button("Rechazar").disabled).toBe(true);
    await user.click(button("Rechazar"));
    expect(server.calls).toHaveLength(0);
  });
});

describe("cerrar", () => {
  it.each([
    ["una señal", { signals: [openSignal()] }, "/api/signals/XAUUSD-1/close?symbol=XAUUSD"],
    ["una de fuera del bot", { positions: [position()] }, "/api/positions/601/close?symbol=XAUUSD"],
    ["una de Telegram", { telegram: telegramView([telegramTrade()]) }, "/api/telegram/100%3A3/close"],
  ])("%s: con dos clics y una sola petición", async (_, changes, url) => {
    const { server, user } = renderApp(changes);
    const card = within(screen.getByRole("heading", { name: /Aceptadas|Abiertas fuera del bot|Telegram/ }).parentElement!);
    await user.click(card.getByRole("button", { name: "Cerrar" }));
    expect(server.calls).toHaveLength(0);
    act(() => vi.advanceTimersByTime(500));
    await user.dblClick(button("Confirmar cierre"));
    expect(server.calls).toEqual([{ method: "POST", url, body: undefined }]);
  });

  it("en grupo: enseña cuántas y cuánto, pide confirmar y cuenta qué pasó", async () => {
    const { server, user } = renderApp({ signals: [openSignal()], positions: [position()] });
    const menu = button("Cerrar operaciones de XAUUSD");
    await user.click(menu);
    const group = button(/^Rentables/);
    expect(group.textContent).toMatch(/\+0[.,]25/);
    await user.click(group);
    expect(server.calls).toHaveLength(0);
    act(() => vi.advanceTimersByTime(500));
    await user.click(button(/Confirmar/));
    expect(server.calls).toEqual([
      { method: "POST", url: "/api/close-trades?symbol=XAUUSD", body: { which: "profit" } },
    ]);
    await server.reply({ body: { closed: 1, pnl: 0.25, gone: 0, errors: [], signals: [], positions: [] } });
    expect(screen.getByText(/Se cerró 1 operación de XAUUSD/)).toBeDefined();
  });
});

describe("SL y TP arrastrados en la gráfica", () => {
  it.each([
    ["una señal", { signals: [openSignal()] }, "XAUUSD-1", "/api/signals/XAUUSD-1/levels?symbol=XAUUSD"],
    ["una de Telegram", { telegram: telegramView([telegramTrade()]) }, "tg-100:3", "/api/telegram/100%3A3/levels"],
    ["una de fuera", { positions: [position()] }, "pos-601", "/api/positions/601/levels?symbol=XAUUSD"],
  ])("%s: envía solo el nivel movido y, si se rechaza, lo dice en su tarjeta", async (_, changes, id, url) => {
    const { server } = renderApp(changes);
    const sent = drop(id, { tp: 2300.5 });
    expect(server.calls).toEqual([{ method: "PUT", url, body: { sl: null, tp: 2300.5 } }]);
    await server.reply({ status: 409, body: { detail: "El TP de una venta tiene que quedar por debajo." } });
    expect(await sent).toBe(false);
    expect(alertTexts()).toEqual([expect.stringContaining("El TP de una venta tiene que quedar por debajo.")]);
  });

  it("si no se sabe si entró, no deja mover nada más de esa operación hasta comprobarlo", async () => {
    const { server, user } = renderApp({ signals: [openSignal()] });
    const first = drop("XAUUSD-1", { sl: 2270.1, tp: 2310 });
    expect(server.calls[0]?.body).toEqual({ sl: 2270.1, tp: 2310 });
    await server.reply({ status: 504, body: { detail: "Sin respuesta." } });
    expect(await first).toBe(false);
    expect(await drop("XAUUSD-1", { sl: 2271 })).toBe(false);
    expect(server.calls).toHaveLength(1);
    await user.click(button("Ya lo comprobé"));
    const second = drop("XAUUSD-1", { sl: 2271 });
    await server.reply({ body: { signals: [openSignal({ sl: 2271 })] } });
    expect(await second).toBe(true);
    expect(server.calls).toHaveLength(2);
  });

  it("una operación que ya no está, o sin conexión, no envía nada", async () => {
    const { server } = renderApp({ signals: [openSignal()] });
    expect(await drop("XAUUSD-9", { tp: 2300 })).toBe(false);
    FakeSocket.last.drop();
    expect(await drop("XAUUSD-1", { tp: 2300 })).toBe(false);
    expect(server.calls).toHaveLength(0);
  });
});

describe("cerrar en TP", () => {
  it.each([
    ["una señal", { signals: [openSignal()] }, "/api/signals/XAUUSD-1/close-at?symbol=XAUUSD"],
    ["una de Telegram", { telegram: telegramView([telegramTrade()]) }, "/api/telegram/100%3A3/close-at"],
  ])("%s: una sola petición, y no se repite si no se sabe cómo acabó", async (_, changes, url) => {
    const { server, user } = renderApp(changes);
    const choices = within(screen.getByRole("group", { name: "Cerrar la posición entera al llegar a un TP" }));
    const target = choices.getByRole<HTMLButtonElement>("button", { name: "TP3" });
    await user.dblClick(target);
    expect(server.calls).toEqual([{ method: "PUT", url, body: { tp: 3 } }]);
    await server.reply({ status: 504, body: { detail: "Sin respuesta." } });
    expect(target.disabled).toBe(true);
    expect(server.calls).toHaveLength(1);
  });

  it("todas las del símbolo: pulsando el elegido se apaga", async () => {
    const { server, user } = renderApp({ close_at_all: { XAUUSD: 2 } });
    const choices = within(screen.getByRole("group", { name: "Cerrar las de XAUUSD en" }));
    await user.click(choices.getByRole("button", { name: "TP2" }));
    expect(server.calls).toEqual([{ method: "PUT", url: "/api/close-at-all?symbol=XAUUSD", body: { tp: null } }]);
    await server.reply({ body: { close_at_all: {}, errors: ["#7: rechazado"] } });
    expect(choices.getByRole("button", { name: "TP2" }).getAttribute("aria-pressed")).toBe("false");
    expect(alertTexts()).toEqual([expect.stringContaining("#7: rechazado")]);
  });
});

describe("cuenta", () => {
  it("real: lo avisa", async () => {
    const confirm = vi.fn(() => false);
    vi.stubGlobal("confirm", confirm);
    const { server, user } = renderApp({ signals: [signal()], account: account({ demo: false }) });
    expect(screen.getByText("Modo operar · cuenta REAL")).toBeDefined();
    expect(button("Aceptar").title).toContain("REAL");
    await user.click(screen.getByRole("checkbox", { name: "Ejecutar solas" }));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("operaciones REALES"));
    expect(server.calls).toHaveLength(0);
  });

  it("demo: no dice REAL", () => {
    renderApp({ signals: [signal()] });
    expect(screen.getByText("Modo operar")).toBeDefined();
    expect(button("Aceptar").title).not.toContain("REAL");
  });
});

describe("conexión", () => {
  it("al cortarse avisa, no deja enviar órdenes y se reconecta; al volver olvida lo de antes", () => {
    renderApp({ signals: [signal()] });
    expect(button("Aceptar").disabled).toBe(false);
    FakeSocket.last.drop();
    expect(screen.getByText(/Sin conexión con el servidor local/)).toBeDefined();
    expect(alertTexts()).toEqual([expect.stringMatching(/son de las \d+:\d+.*no los de ahora/)]);
    expect(button("Aceptar").disabled).toBe(true);

    const before = FakeSocket.all.length;
    act(() => vi.advanceTimersByTime(2000));
    expect(FakeSocket.all).toHaveLength(before + 1);
    FakeSocket.last.open();
    expect(button("Aceptar").disabled).toBe(true);
    FakeSocket.last.receive(history());
    expect(screen.queryByRole("button", { name: "Aceptar" })).toBeNull();
    expect(alertTexts()).toEqual([]);
  });

  it("MetaTrader cerrado: lo dice y no deja enviar órdenes", () => {
    renderApp({ signals: [signal()] });
    FakeSocket.last.receive({ type: "status", message: "MetaTrader 5 cerrado" });
    expect(screen.getByText(/MetaTrader 5 cerrado o no responde/)).toBeDefined();
    expect(button("Aceptar").disabled).toBe(true);
  });
});

describe("lotaje", () => {
  it("lo escrito no se pierde al llegar datos, se guarda y un 422 se puede leer", async () => {
    const { server, user } = renderApp();
    const input = screen.getByRole<HTMLInputElement>("spinbutton", { name: /Lotaje ·/ });
    await user.clear(input);
    await user.type(input, "0.5");
    FakeSocket.last.receive(history());
    expect(input.value).toBe("0.5");
    await user.click(button("Guardar"));
    expect(server.calls.at(-1)).toEqual({ method: "PUT", url: "/api/lot?symbol=XAUUSD", body: { lot: 0.5 } });
    await server.reply({ status: 422, body: { detail: [{ loc: ["body", "lot"], msg: "valor no válido" }] } });
    expect(screen.getByText("Datos no válidos (lot: valor no válido)")).toBeDefined();
    await user.click(button("Guardar"));
    await server.reply({ body: { symbol: "XAUUSD", lot: 0.5, min: 0.01, max: 50, step: 0.01 } });
    expect(screen.getByText("Guardado: 0.50 lotes")).toBeDefined();
  });
});

describe("avisos de otros símbolos", () => {
  const alert = (id: string, symbol = "EURUSD") =>
    ({ ...signal({ id, symbol }), kind: "signal", ttl: 10, digits: 5 }) as never;

  it("como mucho tres, sin repetir ni del símbolo que se mira, y caducan", () => {
    renderApp();
    FakeSocket.last.receive(update({ alerts: [alert("a"), alert("b"), alert("c"), alert("d"), alert("x", "XAUUSD")] }));
    FakeSocket.last.receive(update({ alerts: [alert("d")] }));
    expect(screen.getAllByTitle("Ver en EURUSD")).toHaveLength(3);
    expect(screen.queryByTitle("Ver en XAUUSD")).toBeNull();
    act(() => vi.advanceTimersByTime(10_000));
    act(() => vi.advanceTimersByTime(200));
    expect(screen.queryByTitle("Ver en EURUSD")).toBeNull();
  });

  it("al pulsarlo, va a su símbolo", async () => {
    const { user } = renderApp();
    FakeSocket.last.receive(update({ alerts: [alert("a")] }));
    await user.click(screen.getByTitle("Ver en EURUSD"));
    expect(FakeSocket.last.url).toContain("symbol=EURUSD");
    expect(screen.queryByTitle("Ver en EURUSD")).toBeNull();
  });
});
