import type { CreatePriceLineOptions, IPriceLine, ISeriesApi } from "lightweight-charts";

/** Un grupo de líneas de precio que se cambia entero. */
export class PriceLines {
  readonly #series: ISeriesApi<"Candlestick">;
  #lines: IPriceLine[] = [];

  constructor(series: ISeriesApi<"Candlestick">) {
    this.#series = series;
  }

  replace(options: readonly CreatePriceLineOptions[]): void {
    for (const line of this.#lines) this.#series.removePriceLine(line);
    this.#lines = options.map((line) => this.#series.createPriceLine(line));
  }
}
