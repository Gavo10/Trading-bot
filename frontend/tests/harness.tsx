import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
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
  /** Los meses que pidió el calendario: se responden solos con `month`, sin pasar por `calls`. */
  readonly months: string[] = [];
  month: unknown = { all: { currency: "USD", days: [] }, mobile: { currency: "USD", days: [] }, telegram: { currency: "USD", days: [] }, operated: { currency: "USD", days: [] } };
  readonly #waiting: { url: string; resolve: (response: Response) => void; reject: (error: Error) => void }[] = [];

  fetch = (url: string, init: RequestInit = {}): Promise<Response> => {
    if (url.startsWith("/api/daily/month")) {
      this.months.push(url);
      return Promise.resolve(new Response(JSON.stringify(this.month), { status: 200 }));
    }
    const body: unknown = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    this.calls.push({ method: init.method ?? "GET", url, body });
    return new Promise((resolve, reject) => this.#waiting.push({ url, resolve, reject }));
  };

  /** Responde a la petición más antigua, o a la más antigua de `url`. */
  reply = ({ status = 200, body = {} }: Reply = {}, url = "") =>
    act(async () => this.#next(url).resolve(new Response(JSON.stringify(body), { status })));
  /** Lo mismo con la más nueva, para que las respuestas lleguen desordenadas. */
  replyLast = ({ status = 200, body = {} }: Reply = {}, url = "") => {
    const index = this.#waiting.findLastIndex((request) => request.url.startsWith(url));
    const [last] = this.#waiting.splice(index, 1);
    return act(async () => last?.resolve(new Response(JSON.stringify(body), { status })));
  };
  fail = (url = "") => act(async () => this.#next(url).reject(new TypeError("Failed to fetch")));
  /** Cuántas peticiones se han hecho a `url`. */
  count = (url: string) => this.calls.filter((call) => call.url.startsWith(url)).length;

  #next(url: string) {
    const index = this.#waiting.findIndex((request) => request.url.startsWith(url));
    const [next] = index < 0 ? [] : this.#waiting.splice(index, 1);
    if (!next) throw new Error(`No hay ninguna petición en marcha a ${url || "ninguna parte"}`);
    return next;
  }
}

/** Lo que el navegador tiene y jsdom no, y un servidor que maneja la prueba. */
function fakeBrowser(): FakeServer {
  FakeSocket.all = [];
  const server = new FakeServer();
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("fetch", server.fetch);
  vi.stubGlobal("ResizeObserver", class {
    readonly #onResize: () => void;
    constructor(onResize: () => void) {
      this.#onResize = onResize;
    }
    observe() {
      this.#onResize();
    }
    disconnect() {}
  });
  vi.stubGlobal("matchMedia", () => new EventTarget());
  HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) {
    this.open = true;
  };
  Element.prototype.scrollIntoView ??= () => {};
  vi.stubGlobal("CSS", { escape: (text: string) => text });
  return server;
}

/** Una parte de la página, conectada y con `history` recibido. */
export function renderConnected(element: ReactNode, instrument: Partial<HistoryMessage> = {}) {
  const server = fakeBrowser();
  const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) });
  render(
    <LiveProvider connection={new LiveConnection()}>
      {element}
    </LiveProvider>,
  );
  FakeSocket.last.open();
  FakeSocket.last.receive(history(instrument));
  return { server, user };
}

/** La página entera, conectada, con `history` y un primer `update`. */
export function renderApp(changes: Omit<Partial<UpdateMessage>, "type"> = {}, instrument: Partial<HistoryMessage> = {}) {
  const { server, user } = renderConnected(<App />, instrument);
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
