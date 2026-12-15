import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { App } from "@/app/App";
import type { HistoryMessage, UpdateMessage } from "@/shared/api/contract";
import { LiveProvider } from "@/shared/live/LiveProvider";
import { LiveConnection } from "@/shared/live/connection";
import type { LiveMessage } from "@/shared/live/state";
import { account, autoAgent, backtest, history, patternsAgent, telegramView, update, zonesAgent } from "./builders";

/** Un WebSocket que maneja la prueba. */
export class FakeSocket extends EventTarget {
  static all: FakeSocket[] = [];
  static get last(): FakeSocket {
    const socket = FakeSocket.all.at(-1);
    if (!socket) throw new Error("No se abrió ningún WebSocket");
    return socket;
  }

  readonly url: string;
  constructor(url: string) {
    super();
    this.url = url;
    FakeSocket.all.push(this);
  }

  open = () => act(() => this.dispatchEvent(new Event("open")));
  receive = (message: LiveMessage) =>
    act(() => this.dispatchEvent(new MessageEvent("message", { data: JSON.stringify(message) })));
  drop = () => act(() => this.dispatchEvent(new Event("close")));
  close(): void {
    // lo cierra la página: ya no le importa lo que llegue
  }
}

interface Reply {
  status?: number;
  body?: unknown;
}

/** Las peticiones que hizo la página y cómo responderlas; cada una espera hasta que la prueba responde. */
export class FakeServer {
  readonly calls: { method: string; url: string; body: unknown }[] = [];
  readonly #waiting: { resolve: (response: Response) => void; reject: (error: Error) => void }[] = [];

  fetch = (url: string, init: RequestInit = {}): Promise<Response> => {
    const body: unknown = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    this.calls.push({ method: init.method ?? "GET", url, body });
    return new Promise((resolve, reject) => this.#waiting.push({ resolve, reject }));
  };

  reply = ({ status = 200, body = {} }: Reply = {}) =>
    act(async () => this.#next().resolve(new Response(JSON.stringify(body), { status })));
  fail = () => act(async () => this.#next().reject(new TypeError("Failed to fetch")));

  #next() {
    const next = this.#waiting.shift();
    if (!next) throw new Error("No hay ninguna petición en marcha");
    return next;
  }
}

/** El Panel entero, conectado, con `history` y un primer `update`. */
export function renderPanel(changes: Omit<Partial<UpdateMessage>, "type"> = {}, instrument: Partial<HistoryMessage> = {}) {
  FakeSocket.all = [];
  const server = new FakeServer();
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("fetch", server.fetch);
  vi.stubGlobal("ResizeObserver", class {
    observe() {}
    disconnect() {}
  });
  vi.stubGlobal("matchMedia", () => new EventTarget());
  HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) {
    this.open = true;
  };
  Element.prototype.scrollIntoView ??= () => {};
  vi.stubGlobal("CSS", { escape: (text: string) => text });

  const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) });
  render(
    <LiveProvider connection={new LiveConnection()}>
      <App />
    </LiveProvider>,
  );
  FakeSocket.last.open();
  FakeSocket.last.receive(history(instrument));
  FakeSocket.last.receive(
    update({
      account: account(),
      patterns_agent: patternsAgent,
      zones_agent: zonesAgent,
      auto_agent: autoAgent,
      telegram: telegramView(),
      backtest,
      close_at_all: {},
      signals: [],
      positions: [],
      ...changes,
    }),
  );
  /** Los dos clics de una confirmación, con la pausa que exige. */
  const confirm = async (label: string, confirmLabel: string) => {
    await user.click(screen.getByRole("button", { name: label }));
    act(() => vi.advanceTimersByTime(500));
    await user.click(screen.getByRole("button", { name: confirmLabel }));
  };
  return { server, user, confirm };
}

export const button = (name: string | RegExp) => screen.getByRole<HTMLButtonElement>("button", { name });
