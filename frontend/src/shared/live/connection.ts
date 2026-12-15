import { STORAGE_KEYS, readText, writeText } from "../lib/storage";
import { type Store, createStore } from "../lib/store";
import { type Timeframe, isTimeframe } from "../trading/timeframes";
import {
  type LiveMessage,
  type LiveState,
  applyMessage,
  initialState,
  selectChart,
  socketClosed,
  socketOpened,
} from "./state";

const RECONNECT_MS = 2000;
const DEFAULT_TIMEFRAME: Timeframe = "M15";

/**
 * La conexión con `/ws`: una por símbolo y temporalidad. Cada mensaje se incorpora a `store` y después llega a quien se
 * haya suscrito con `onMessage` (la gráfica y los avisos, que necesitan cada mensaje y no solo el estado).
 */
export class LiveConnection {
  readonly store: Store<LiveState>;
  #socket: WebSocket | null = null;
  #retry: ReturnType<typeof setTimeout> | undefined;
  readonly #listeners = new Set<(message: LiveMessage) => void>();

  constructor() {
    const timeframe = readText(STORAGE_KEYS.timeframe);
    this.store = createStore(
      initialState(readText(STORAGE_KEYS.symbol), isTimeframe(timeframe) ? timeframe : DEFAULT_TIMEFRAME),
    );
  }

  connect = (): void => {
    this.disconnect();
    const { symbolKey, timeframe } = this.store.get();
    const query = new URLSearchParams({ timeframe, ...(symbolKey && { symbol: symbolKey }) });
    const socket = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws?${query}`);
    this.#socket = socket;
    const isCurrent = () => this.#socket === socket; // lo que llegue tarde de una conexión anterior no vale
    socket.addEventListener("open", () => {
      if (isCurrent()) this.store.set(socketOpened(this.store.get()));
    });
    socket.addEventListener("message", (event: MessageEvent<string>) => {
      if (isCurrent()) this.#receive(JSON.parse(event.data) as LiveMessage);
    });
    socket.addEventListener("close", () => {
      if (!isCurrent()) return;
      this.store.set(socketClosed(this.store.get()));
      this.#retry = setTimeout(this.connect, RECONNECT_MS);
    });
  };

  disconnect = (): void => {
    clearTimeout(this.#retry);
    const socket = this.#socket;
    this.#socket = null;
    socket?.close();
  };

  selectSymbol = (symbol: string): void => {
    writeText(STORAGE_KEYS.symbol, symbol);
    this.store.set(selectChart(this.store.get(), { symbol }));
    this.connect();
  };

  selectTimeframe = (timeframe: Timeframe): void => {
    writeText(STORAGE_KEYS.timeframe, timeframe);
    this.store.set(selectChart(this.store.get(), { timeframe }));
    this.connect();
  };

  onMessage = (listener: (message: LiveMessage) => void): (() => void) => {
    this.#listeners.add(listener);
    return () => this.#listeners.delete(listener);
  };

  #receive(message: LiveMessage): void {
    this.store.set(applyMessage(this.store.get(), message, Date.now()));
    if (message.type === "history") writeText(STORAGE_KEYS.symbol, message.symbol_key);
    for (const listener of this.#listeners) listener(message);
  }
}
