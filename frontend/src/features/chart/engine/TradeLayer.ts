import type { ChartTrade } from "@/shared/trading/trades";
import { Layer } from "@/shared/chart/Layer";
import type { TimeScale } from "@/shared/chart/TimeScale";
import type { BoxEdge, BoxSpans } from "./boxSpans";
import { type CanvasTarget, cssColor, withAlpha } from "@/shared/chart/canvas";

const MIN_WIDTH = 8;

interface Placed {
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
  readonly #scale: TimeScale;
  readonly #spans: BoxSpans;
  readonly #colors = {
    profit: withAlpha(cssColor("--up"), 0.16),
    risk: withAlpha(cssColor("--down"), 0.16),
    entry: cssColor("--text-secondary"),
  };

  constructor(trade: ChartTrade, scale: TimeScale, spans: BoxSpans) {
    super([{ zOrder: "bottom", draw: (target) => this.#draw(target) }]);
    this.trade = trade;
    this.#scale = scale;
    this.#spans = spans;
  }

  protected place(): void {
    this.placed = null;
    const { series, trade } = this;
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
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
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
    });
  }
}
