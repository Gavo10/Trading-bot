import type { Fibonacci, FibonacciLevel } from "@/shared/api/contract";
import { Layer } from "./Layer";
import type { TimeScale } from "./TimeScale";
import { type Box, type CanvasTarget, LABEL_FONT, cssColor, overlaps, withAlpha } from "./canvas";

const LABEL_ORDER = [0, 1, 0.618, 0.5, 0.382, 1.272, 1.618, 0.236, 0.786]; // si no caben todas, estas primero
const POCKET = [0.5, 0.618]; // la zona que más se mira para entrar

/** 0.618 -> «61.8 %» */
const ratioText = (ratio: number): string => `${Number((ratio * 100).toFixed(1))} %`;

interface Placed {
  fib: Fibonacci;
  a: { x: number; y: number };
  b: { x: number; y: number };
  left: number;
  right: number;
  lines: (FibonacciLevel & { y: number })[];
}

/** El último impulso, de A a B, con su retroceso y su extensión. Las líneas, debajo de las velas; las etiquetas, encima. */
export class FibonacciLayer extends Layer {
  readonly #scale: TimeScale;
  readonly #reserved: () => Box[];
  #fib: Fibonacci | null = null;
  #placed: Placed | null = null;
  #colors = { fib: "", text: "", surface: "" };
  #formatPrice: (price: number) => string = String;

  constructor(scale: TimeScale, reserved: () => Box[]) {
    super([
      { zOrder: "bottom", draw: (target) => this.#drawLines(target) },
      { zOrder: "top", draw: (target) => this.#drawLabels(target) },
    ]);
    this.#scale = scale;
    this.#reserved = reserved;
    this.applyTheme();
  }

  applyTheme(): void {
    this.#colors = { fib: cssColor("--fib"), text: cssColor("--text-secondary"), surface: cssColor("--surface-1") };
    this.redraw();
  }

  setFibonacci(fib: Fibonacci | null, formatPrice: (price: number) => string): void {
    this.#fib = fib;
    this.#formatPrice = formatPrice;
    this.redraw();
  }

  protected place(): void {
    const { series } = this;
    const fib = this.#fib;
    this.#placed = null;
    if (!fib || !series) return;
    const point = ({ time, price }: Fibonacci["a"]) => {
      const x = this.#scale.center(time);
      const y = series.priceToCoordinate(price);
      return x === null || y === null ? null : { x, y };
    };
    const [a, b] = [point(fib.a), point(fib.b)];
    const right = this.#scale.width;
    if (!a || !b || a.x > right) return;
    const lines = fib.levels.flatMap((level) => {
      const y = series.priceToCoordinate(level.price);
      return y === null ? [] : { ...level, y };
    });
    this.#placed = { fib, a, b, left: Math.max(a.x, 0), right, lines };
  }

  #drawLines(target: CanvasTarget): void {
    const placed = this.#placed;
    if (!placed) return;
    const { a, b, lines } = placed;
    const color = this.#colors.fib;
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
      const [left, right] = [Math.round(placed.left * h), Math.round(placed.right * h)];
      const pocket = lines.filter((line) => POCKET.includes(line.ratio)).map((line) => Math.round(line.y * v));
      if (pocket.length === POCKET.length) {
        const top = Math.min(...pocket);
        context.fillStyle = withAlpha(color, 0.1);
        context.fillRect(left, top, right - left, Math.max(...pocket) - top);
      }
      const width = Math.max(1, Math.round(h));
      const stroke = (from: [number, number], to: [number, number], alpha: number, dash: number[]) => {
        context.strokeStyle = withAlpha(color, alpha);
        context.setLineDash(dash);
        context.beginPath();
        context.moveTo(...from);
        context.lineTo(...to);
        context.stroke();
      };
      context.lineWidth = width;
      for (const line of lines) {
        const y = Math.round(line.y * v) + (width % 2 ? 0.5 : 0);
        const dash = line.kind === "extension" ? [5 * h, 4 * h] : [];
        stroke([left, y], [right, y], line.kind === "edge" ? 0.95 : 0.75, dash);
      }
      stroke([a.x * h, a.y * v], [b.x * h, b.y * v], 0.7, [3 * h, 3 * h]);
      context.setLineDash([]);
    });
  }

  /** «61.8 %  4019.75» encima de cada línea, y A y B junto a sus puntas. Una etiqueta que pisaría a otra no se dibuja. */
  #drawLabels(target: CanvasTarget): void {
    const placed = this.#placed;
    if (!placed) return;
    const { a, b, left, right, lines, fib } = placed;
    target.useMediaCoordinateSpace(({ context }) => {
      const taken = this.#reserved();
      context.font = `600 ${LABEL_FONT}`;
      context.textBaseline = "bottom";
      for (const ratio of LABEL_ORDER) {
        const line = lines.find((level) => level.ratio === ratio);
        if (!line) continue;
        const text = `${ratioText(ratio)}  ${this.#formatPrice(line.price)}`;
        const label = {
          left: left + 2,
          right: left + 6 + context.measureText(text).width,
          top: line.y - 13,
          bottom: line.y - 1,
        };
        if (label.top < 0 || label.right > right || taken.some((other) => overlaps(other, label))) continue;
        taken.push(label);
        context.fillStyle = withAlpha(this.#colors.surface, 0.8);
        context.fillRect(label.left, label.top, label.right - label.left, label.bottom - label.top);
        context.fillStyle = this.#colors.text;
        context.fillText(text, left + 4, line.y - 2);
      }
      context.fillStyle = this.#colors.text;
      context.font = '700 11px system-ui, -apple-system, "Segoe UI", sans-serif';
      context.textBaseline = "middle";
      context.textAlign = "center";
      const below = fib.dir > 0 ? 11 : -11;
      for (const [name, { x, y }, offset] of [["A", a, below], ["B", b, -below]] as const) {
        if (x >= 0 && x <= right) context.fillText(name, x, y + offset);
      }
      context.textAlign = "start";
    });
  }
}
