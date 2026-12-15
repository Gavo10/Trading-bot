import { CandlestickSeries, type IChartApi, type ISeriesApi, createChart } from "lightweight-charts";
import type { FibonacciResponse } from "@/shared/api/contract";
import { FibonacciLayer } from "@/shared/chart/FibonacciLayer";
import { TimeScale } from "@/shared/chart/TimeScale";
import { autoscaleWith } from "@/shared/chart/autoscale";
import { toSeriesData } from "@/shared/chart/seriesData";
import { applyChartTheme, chartOptions } from "@/shared/chart/theme";
import { Timeline } from "@/shared/chart/timeline";
import { timeframeSeconds } from "@/shared/trading/timeframes";

const BARS_BEFORE = 12;
const BARS_AFTER = 3;

/** Las velas del último impulso, desde un poco antes de A, con sus niveles. */
export class ImpulseChart {
  readonly #chart: IChartApi;
  readonly #candles: ISeriesApi<"Candlestick">;
  readonly #timeline = new Timeline();
  readonly #layer: FibonacciLayer;
  #levels: readonly number[] = [];
  #framed: number | null = null;

  constructor(container: HTMLElement) {
    // Al cambiar de tamaño se sigue viendo el impulso entero.
    this.#chart = createChart(container, chartOptions({ rightOffset: 4, lockVisibleTimeRangeOnResize: true }));
    this.#candles = this.#chart.addSeries(CandlestickSeries, {
      borderVisible: false,
      priceLineVisible: false,
      autoscaleInfoProvider: autoscaleWith(() => this.#levels),
    });
    this.#layer = new FibonacciLayer(new TimeScale(this.#chart, this.#timeline), () => []);
    this.#candles.attachPrimitive(this.#layer);
  }

  destroy(): void {
    this.#chart.remove();
  }

  /** Solo se encuadra al empezar otro impulso: así una actualización no mueve el zoom. */
  show({ bars, fib, digits, timeframe }: FibonacciResponse): void {
    this.#candles.applyOptions({ priceFormat: { type: "price", precision: digits, minMove: 1 / 10 ** digits } });
    this.#levels = fib?.levels.map((level) => level.price) ?? [];
    this.#timeline.reset(bars, timeframeSeconds(timeframe));
    this.#candles.setData(toSeriesData(bars));
    this.#layer.setFibonacci(fib, (price) => price.toFixed(digits));
    const start = fib?.a.time ?? 0;
    if (this.#framed === start || !bars.length) return;
    this.#framed = start;
    const from = fib ? Math.max(0, bars.findIndex((bar) => bar.time >= start) - BARS_BEFORE) : 0;
    this.#chart.timeScale().setVisibleLogicalRange({ from, to: bars.length + BARS_AFTER });
  }

  applyTheme(): void {
    applyChartTheme(this.#chart, this.#candles);
    this.#layer.applyTheme();
  }
}
