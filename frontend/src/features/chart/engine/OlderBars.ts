import type { IChartApi, ISeriesApi, LogicalRange } from "lightweight-charts";
import type { Candle, HistoryMessage, OlderBarsResponse } from "@/shared/api/contract";
import { serverDate } from "@/shared/lib/format";
import { type Store, createStore } from "@/shared/lib/store";
import type { Timeline } from "@/shared/chart/timeline";
import { toSeriesData } from "@/shared/chart/seriesData";

const MIN_AHEAD = 750;
const RETRY_MS = 5000;
const NEAR_LIMIT = 0.95;

export type FetchOlder = (source: { symbol: string; timeframe: string; before: number }) => Promise<OlderBarsResponse>;

interface Progress {
  symbol: string;
  timeframe: string;
  isLoading: boolean;
  isRetrying: boolean;
  end: { maxBars: number | null } | null;
}

/** Pide velas anteriores por bloques al acercarse al borde izquierdo. `note`: lo que se enseña cuando está a la vista. */
export class OlderBars {
  readonly note: Store<string> = createStore("");
  readonly #chart: IChartApi;
  readonly #series: ISeriesApi<"Candlestick">;
  readonly #timeline: Timeline;
  readonly #fetch: FetchOlder;
  #progress: Progress | null = null;
  #retry: ReturnType<typeof setTimeout> | undefined;

  constructor(chart: IChartApi, series: ISeriesApi<"Candlestick">, timeline: Timeline, fetchOlder: FetchOlder) {
    this.#chart = chart;
    this.#series = series;
    this.#timeline = timeline;
    this.#fetch = fetchOlder;
    chart.timeScale().subscribeVisibleLogicalRangeChange(this.check);
  }

  restart(history: Pick<HistoryMessage, "symbol_key" | "timeframe">): void {
    this.stop();
    this.#progress = {
      symbol: history.symbol_key,
      timeframe: history.timeframe,
      isLoading: false,
      isRetrying: false,
      end: null,
    };
    // La gráfica se centra en el siguiente fotograma. Si las velas anteriores llegaran antes (pestaña oculta), se
    // quedaría enseñando velas de hace semanas.
    requestAnimationFrame(this.check);
  }

  stop(): void {
    clearTimeout(this.#retry);
    this.#progress = null;
  }

  /** Cuando por la izquierda queda menos de una pantalla, y nunca menos de 750 velas. */
  check = (): void => {
    const range = this.#chart.timeScale().getVisibleLogicalRange();
    this.#updateNote(range);
    const progress = this.#progress;
    const before = this.#timeline.first;
    if (!progress || !range || before === null || progress.isLoading || progress.isRetrying || progress.end) return;
    if (range.from <= Math.max(MIN_AHEAD, range.to - range.from)) void this.#load(progress, before);
  };

  async #load(progress: Progress, before: number): Promise<void> {
    const isCurrent = () => this.#progress === progress; // cambió la gráfica mientras llegaban
    progress.isLoading = true;
    this.#updateNote(this.#chart.timeScale().getVisibleLogicalRange());
    try {
      const response = await this.#fetch({ symbol: progress.symbol, timeframe: progress.timeframe, before });
      if (!isCurrent()) return;
      const bars = response.bars.filter((bar) => bar.time < before);
      if (bars.length) this.#prepend(bars);
      if (response.end || !bars.length) progress.end = { maxBars: response.max_bars ?? null };
    } catch {
      if (!isCurrent()) return;
      progress.isRetrying = true; // p. ej. el servidor se está reiniciando
      this.#retry = setTimeout(() => {
        progress.isRetrying = false;
        this.check();
      }, RETRY_MS);
    } finally {
      progress.isLoading = false;
    }
    this.check();
  }

  #prepend(bars: readonly Candle[]): void {
    const loaded = this.#series.data();
    this.#timeline.prepend(bars);
    this.#series.setData([...toSeriesData(bars), ...loaded]);
  }

  #updateNote(range: LogicalRange | null): void {
    this.note.set(range && range.from < 1 ? this.#noteText() : "");
  }

  #noteText(): string {
    const progress = this.#progress;
    const first = this.#timeline.first;
    if (!progress || first === null) return "";
    if (progress.isLoading) return "Cargando velas anteriores…";
    if (!progress.end) return "";
    const { maxBars } = progress.end;
    const count = this.#timeline.length;
    return maxBars && count >= maxBars * NEAR_LIMIT
      ? `Límite de MetaTrader: ${count.toLocaleString("es")} velas por temporalidad. Para ver más, sube el máximo de ` +
          "barras en Herramientas › Opciones › Gráficos y reinicia MetaTrader."
      : `Inicio del historial de ${progress.timeframe} en Vantage: ${serverDate(first)}`;
  }
}
