import type {
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  PrimitivePaneViewZOrder,
  SeriesAttachedParameter,
  Time,
} from "lightweight-charts";
import type { CanvasTarget } from "./canvas";

/** Lo común de los dibujos propios de la gráfica: `place` calcula los píxeles y cada vista los dibuja. */
export abstract class Layer implements ISeriesPrimitive<Time> {
  protected series: ISeriesApi<"Candlestick"> | null = null;
  #requestUpdate: (() => void) | null = null;
  readonly #views: readonly IPrimitivePaneView[];

  protected constructor(views: readonly { zOrder: PrimitivePaneViewZOrder; draw: (target: CanvasTarget) => void }[]) {
    this.#views = views.map(({ zOrder, draw }) => ({ zOrder: () => zOrder, renderer: () => ({ draw }) }));
  }

  protected abstract place(): void;

  redraw(): void {
    this.#requestUpdate?.();
  }

  attached({ series, requestUpdate }: SeriesAttachedParameter<Time>): void {
    this.series = series as ISeriesApi<"Candlestick">;
    this.#requestUpdate = requestUpdate;
    requestUpdate();
  }

  detached(): void {
    this.series = null;
    this.#requestUpdate = null;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return this.#views;
  }

  updateAllViews(): void {
    this.place();
  }
}
