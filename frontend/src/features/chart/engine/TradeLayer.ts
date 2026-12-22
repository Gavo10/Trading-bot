import type { ChartTrade, TradeLevel } from "@/shared/trading/trades";
import { Layer } from "@/shared/chart/Layer";
import type { TimeScale } from "@/shared/chart/TimeScale";
import type { BoxEdge, BoxSpans } from "./boxSpans";
import { type CanvasTarget, cssColor, withAlpha } from "@/shared/chart/canvas";

const MIN_WIDTH = 8;

export interface Placed {
  x1: number;
  x2: number;
  top: number;
  bottom: number;
  entry: number;
  tp: number | null;
  sl: number | null;
}

/** El recuadro de una operación: beneficio (entrada a TP), riesgo (entrada a SL) y la entrada, debajo de las velas. */
export class TradeLayer extends Layer {
  readonly trade: ChartTrade;
  placed: Placed | null = null;
  /** El borde que se está señalando o arrastrando. */
  hotEdge: BoxEdge | null = null;
  /** La línea del SL o del TP que se está señalando o arrastrando. */
  hotLevel: TradeLevel | null = null;
  /** Dónde se está soltando el SL o el TP, hasta que llega la operación con su nivel nuevo. */
  preview: Partial<Record<TradeLevel, number>> = {};
  readonly #scale: TimeScale;
  readonly #spans: BoxSpans;
  readonly #colors = {
    profit: withAlpha(cssColor("--up"), 0.16),
    risk: withAlpha(cssColor("--down"), 0.16),
    entry: cssColor("--text-secondary"),
    tp: cssColor("--up"),
    sl: cssColor("--down"),
  };

  constructor(trade: ChartTrade, scale: TimeScale, spans: BoxSpans) {
    super([{ zOrder: "bottom", draw: (target) => this.#draw(target) }]);
    this.trade = trade;
    this.#scale = scale;
    this.#spans = spans;
  }

  /** La operación con el SL y el TP que se están arrastrando. */
  get shown(): ChartTrade {
    return { ...this.trade, ...this.preview };
  }

  protected place(): void {
    this.placed = null;
    const { series } = this;
    const trade = this.shown;
    const span = this.#spans.of(trade);
    const x1 = this.#scale.edge(span.start);
    const x2 = this.#scale.edge(span.end);
    const entry = series?.priceToCoordinate(trade.entry) ?? null;
    if (!series || x1 === null || x2 === null || entry === null) return;
    const tp = trade.tp === null ? null : series.priceToCoordinate(trade.tp);
    const sl = trade.sl === null ? null : series.priceToCoordinate(trade.sl);
    const ys = [entry, tp ?? entry, sl ?? entry];
    this.placed = {
      x1,
      x2: Math.max(x2, x1 + MIN_WIDTH),
      top: Math.min(...ys),
      bottom: Math.max(...ys),
      entry,
      tp,
      sl,
    };
  }

  #draw(target: CanvasTarget): void {
    const { placed } = this;
    if (!placed) return;
    target.useBitmapCoordinateSpace(({ context, bitmapSize, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
      const left = Math.round(placed.x1 * h);
      const width = Math.max(2, Math.round(placed.x2 * h) - left);
      const fill = (level: number | null, color: string) => {
        if (level === null) return;
        context.fillStyle = color;
        const top = Math.round(Math.min(placed.entry, level) * v);
        context.fillRect(left, top, width, Math.round(Math.abs(level - placed.entry) * v));
      };
      fill(placed.tp, this.#colors.profit);
      fill(placed.sl, this.#colors.risk);
      context.fillStyle = this.#colors.entry;
      context.fillRect(left, Math.round(placed.entry * v) - Math.floor(v / 2), width, Math.max(1, Math.round(v)));
      const top = Math.round(placed.top * v);
      const height = Math.max(1, Math.round((placed.bottom - placed.top) * v));
      for (const edge of ["start", "end"] as const) {
        const isHot = this.hotEdge === edge;
        const lineWidth = Math.max(1, Math.round((isHot ? 2 : 1) * h));
        context.globalAlpha = isHot ? 1 : 0.35;
        context.fillRect(edge === "start" ? left : left + width - lineWidth, top, lineWidth, height);
      }
      context.globalAlpha = 1;
      const hot = this.hotLevel && placed[this.hotLevel];
      if (this.hotLevel && hot !== null && hot !== undefined) {
        const thickness = Math.max(2, Math.round(2 * v));
        context.fillStyle = this.#colors[this.hotLevel];
        // Hasta el eje de precios: también se agarra a la derecha del recuadro.
        context.fillRect(left, Math.round(hot * v) - Math.floor(thickness / 2), bitmapSize.width - left, thickness);
      }
    });
  }
}
