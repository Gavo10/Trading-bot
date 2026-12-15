import {
  CandlestickSeries,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
  type Time,
  createChart,
} from "lightweight-charts";
import type { Candle, TradeBarsResponse } from "@/shared/api/contract";
import { PriceLines } from "@/shared/chart/PriceLines";
import { TimeScale } from "@/shared/chart/TimeScale";
import { autoscaleWith } from "@/shared/chart/autoscale";
import { cssColor } from "@/shared/chart/canvas";
import { toSeriesData } from "@/shared/chart/seriesData";
import { applyChartTheme, chartOptions } from "@/shared/chart/theme";
import { Timeline } from "@/shared/chart/timeline";
import { createStore } from "@/shared/lib/store";
import { timeframeSeconds } from "@/shared/trading/timeframes";
import { type TradeClock, crosshairText, tickText } from "../lib/tradeClock";
import { type PriceLabel, type TradeView, priceLabels, viewPrices } from "../lib/tradeView";
import { PositionLayer } from "./PositionLayer";

const DEFAULT_DIGITS = 5;
const LABEL_COLORS: Readonly<Record<PriceLabel["tone"], string>> = { up: "--up", down: "--down", ink: "--text-primary" };

/** Las velas de una operación cerrada o en curso, con la operación dibujada. */
export class TradeChart {
  /** La vela bajo el cursor. */
  readonly hovered = createStore<Candle | null>(null);
  readonly #chart: IChartApi;
  readonly #candles: ISeriesApi<"Candlestick">;
  readonly #layer: PositionLayer;
  readonly #labels: PriceLines;
  #levels: readonly number[] = [];
  #framed = "";

  constructor(container: HTMLElement) {
    // Al cambiar de tamaño se sigue viendo la operación entera.
    this.#chart = createChart(container, chartOptions({ rightOffset: 3, lockVisibleTimeRangeOnResize: true }));
    this.#candles = this.#chart.addSeries(CandlestickSeries, {
      borderVisible: false,
      priceLineVisible: false,
      lastValueVisible: false,
      autoscaleInfoProvider: autoscaleWith(() => this.#levels),
    });
    this.#layer = new PositionLayer(new TimeScale(this.#chart, new Timeline()));
    this.#candles.attachPrimitive(this.#layer);
    this.#labels = new PriceLines(this.#candles);
    this.#chart.subscribeCrosshairMove(this.#onCrosshair);
  }

  destroy(): void {
    this.#framed = "";
    this.#chart.remove();
  }

  /** Solo se encuadra al cambiar `frame`: la operación o la temporalidad. Así una actualización no mueve el zoom. */
  show(frame: string, { bars, timeframe }: TradeBarsResponse, view: TradeView, digits: number | undefined): void {
    const precision = digits ?? DEFAULT_DIGITS;
    this.#candles.applyOptions({ priceFormat: { type: "price", precision, minMove: 1 / 10 ** precision } });
    this.#levels = viewPrices(view);
    this.#candles.setData(toSeriesData(bars));
    this.#layer.setTrade(view, bars, timeframeSeconds(timeframe ?? ""));
    this.#labels.replace(
      (bars.length ? priceLabels(view, digits) : []).map(({ price, tone, title }) => ({
        price,
        title,
        color: cssColor(LABEL_COLORS[tone]),
        lineVisible: false,
        axisLabelVisible: true,
      })),
    );
    if (this.#framed === frame || !bars.length) return;
    this.#framed = frame;
    const fit = () => {
      if (this.#framed === frame) this.#chart.timeScale().fitContent();
    };
    fit();
    // Recién abierta, la gráfica toma su tamaño en el cuadro siguiente.
    requestAnimationFrame(() => requestAnimationFrame(fit));
  }

  setClock(clock: TradeClock): void {
    this.#chart.applyOptions({
      timeScale: { tickMarkFormatter: (time: Time, type: number) => tickText(Number(time), type, clock) },
      localization: { timeFormatter: (time: Time) => crosshairText(Number(time), clock) },
    });
  }

  /** Las etiquetas toman su color al ponerlas: después hay que volver a llamar a `show`. */
  applyTheme(): void {
    applyChartTheme(this.#chart, this.#candles);
    this.#layer.applyTheme();
  }

  #onCrosshair = (event: MouseEventParams<Time>): void => {
    this.hovered.set(event.time === undefined ? null : ((event.seriesData.get(this.#candles) ?? null) as Candle | null));
  };
}
