import type { Candle } from "@/shared/api/contract";
import { Layer } from "@/shared/chart/Layer";
import type { TimeScale } from "@/shared/chart/TimeScale";
import { type CanvasTarget, cssColor, withAlpha } from "@/shared/chart/canvas";
import { type TradeView, positionInBars } from "../lib/tradeView";

const MIN_WIDTH = 2;

interface Drawn {
  view: TradeView;
  bars: readonly Candle[];
  step: number;
}

interface Placed {
  left: number;
  right: number;
  entry: number;
  exit: number | null;
  sl: number | null;
  tp: number | null;
  /** Los que van en línea discontinua: los demás TP y los niveles que se movieron. */
  dashed: readonly { y: number; tone: "up" | "down" }[];
}

/**
 * Una operación del historial: las zonas de beneficio y de riesgo, desde que se abrió hasta que se cerró, debajo de las
 * velas; encima, la línea de la entrada al cierre con sus dos puntos.
 */
export class PositionLayer extends Layer {
  readonly #scale: TimeScale;
  #drawn: Drawn | null = null;
  #placed: Placed | null = null;
  #colors = { up: "", down: "", ink: "", muted: "", surface: "" };

  constructor(scale: TimeScale) {
    super([
      { zOrder: "bottom", draw: (target) => this.#drawZones(target) },
      { zOrder: "top", draw: (target) => this.#drawPath(target) },
    ]);
    this.#scale = scale;
  }

  applyTheme(): void {
    this.#colors = {
      up: cssColor("--up"),
      down: cssColor("--down"),
      ink: cssColor("--text-primary"),
      muted: cssColor("--text-secondary"),
      surface: cssColor("--surface-1"),
    };
    this.redraw();
  }

  setTrade(view: TradeView, bars: readonly Candle[], step: number): void {
    this.#drawn = bars.length ? { view, bars, step } : null;
    this.redraw();
  }

  protected place(): void {
    this.#placed = null;
    const { series } = this;
    if (!series || !this.#drawn) return;
    const { view, bars, step } = this.#drawn;
    const x = (time: number) => this.#scale.at(positionInBars(bars, step, time) - 0.5);
    const y = (price: number | null) => (price === null ? null : series.priceToCoordinate(price));
    const [left, right, entry] = [x(view.opened), x(view.closed), y(view.entry)];
    if (left === null || right === null || entry === null) return;
    const dashed = (price: number | null, tone: "up" | "down") => {
      const at = y(price);
      return at === null ? [] : [{ y: at, tone }];
    };
    this.#placed = {
      left,
      right: Math.max(right, left + MIN_WIDTH),
      entry,
      exit: y(view.exit),
      sl: y(view.boxSl),
      tp: y(view.boxTp),
      dashed: [
        ...view.targets.flatMap(({ price }) => dashed(price, "up")),
        ...dashed(view.finalTp, "up"),
        ...dashed(view.finalSl, "down"),
      ],
    };
  }

  #drawZones(target: CanvasTarget): void {
    const placed = this.#placed;
    if (!placed) return;
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
      const left = Math.round(placed.left * h);
      const width = Math.max(MIN_WIDTH, Math.round(placed.right * h) - left);
      const zone = (level: number | null, color: string) => {
        if (level === null) return;
        context.fillStyle = withAlpha(color, 0.16);
        const top = Math.round(Math.min(placed.entry, level) * v);
        context.fillRect(left, top, width, Math.max(1, Math.round(Math.abs(level - placed.entry) * v)));
      };
      zone(placed.tp, this.#colors.up);
      zone(placed.sl, this.#colors.down);

      const thickness = Math.max(1, Math.round(v));
      const topOf = (y: number) => Math.round(y * v) - Math.floor(thickness / 2);
      context.fillStyle = this.#colors.muted;
      context.fillRect(left, topOf(placed.entry), width, thickness);
      const dash = Math.round(4 * h);
      for (const { y, tone } of placed.dashed) {
        context.fillStyle = this.#colors[tone];
        for (let x = left; x < left + width; x += dash * 2) {
          context.fillRect(x, topOf(y), Math.min(dash, left + width - x), thickness);
        }
      }
    });
  }

  #drawPath(target: CanvasTarget): void {
    const placed = this.#placed;
    const view = this.#drawn?.view;
    if (!placed || !view) return;
    const { left, right, entry, exit } = placed;
    const { ink, up, down, muted } = this.#colors;
    target.useMediaCoordinateSpace(({ context }) => {
      if (exit !== null) {
        context.save();
        context.globalAlpha = 0.7;
        context.strokeStyle = ink;
        context.lineWidth = 1.5;
        context.setLineDash([5, 4]);
        context.beginPath();
        context.moveTo(left, entry);
        context.lineTo(right, exit);
        context.stroke();
        context.restore();
      }
      this.#dot(context, left, entry, ink);
      if (exit === null) return;
      // Si sigue abierta es un aro: el precio de ahora.
      if (view.isOpen) this.#dot(context, right, exit, ink, true);
      else this.#dot(context, right, exit, view.profit > 0 ? up : view.profit < 0 ? down : muted);
    });
  }

  /** Con un borde del color del fondo, para distinguirlo sobre las velas. */
  #dot(context: CanvasRenderingContext2D, x: number, y: number, color: string, isRing = false): void {
    const circle = (radius: number) => {
      context.beginPath();
      context.arc(x, y, radius, 0, 2 * Math.PI);
    };
    circle(6);
    context.fillStyle = this.#colors.surface;
    context.fill();
    circle(isRing ? 3.25 : 4);
    if (isRing) {
      context.lineWidth = 1.5;
      context.strokeStyle = color;
      context.stroke();
    } else {
      context.fillStyle = color;
      context.fill();
    }
  }
}
