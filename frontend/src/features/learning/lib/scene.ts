export const WIDTH = 720;
export const HEIGHT = 400;
export const LEFT = 14;
export const RIGHT = 590; // a la derecha del dibujo, la columna de etiquetas

/** [apertura, máximo, mínimo, cierre] */
export type Bar = readonly [number, number, number, number];

/** Un elemento de SVG. */
export interface Shape {
  tag: "line" | "rect" | "circle" | "polyline" | "text" | "tspan" | "g";
  attributes: Readonly<Record<string, string | number>>;
  text?: string;
  children?: readonly Shape[];
}

/** Se ve en los pasos `steps`. Al aparecer en un paso, sale tras los de puesto (`order`) menor. */
export interface SceneItem extends Shape {
  steps: ReadonlySet<number>;
  order: number;
}

/** «3», «2,5», «1-4» o «2-», que es hasta el último paso. */
export type Steps = string;

/** El dibujo de una lección: todo lo que sale en algún paso, en el orden en que se pinta. */
export class Scene {
  readonly items: SceneItem[] = [];
  readonly #lastStep: number;

  constructor(lastStep: number) {
    this.#lastStep = lastStep;
  }

  add(tag: Shape["tag"], attributes: Shape["attributes"], steps: Steps, order = 0): void {
    this.#push({ tag, attributes }, steps, order);
  }

  group(className: string, children: readonly Shape[], steps: Steps, order = 0): void {
    this.#push({ tag: "g", attributes: { className }, children }, steps, order);
  }

  label(x: number, y: number, text: string, steps: Steps, order = 0, textAnchor = "start", className = ""): void {
    this.#push({ tag: "text", attributes: { x, y, textAnchor, className }, text }, steps, order);
  }

  /** Un número grande seguido de un texto normal: «97 % gana». */
  bigLabel(x: number, y: number, figure: string, text: string, steps: Steps, order = 0): void {
    const children: Shape[] = [{ tag: "tspan", attributes: { className: "num" }, text: figure }];
    if (text) children.push({ tag: "tspan", attributes: {}, text });
    this.#push({ tag: "text", attributes: { x, y, className: "strong" }, children }, steps, order);
  }

  /** La escala de unas velas, entre `top` y `bottom`, con los precios de `price`. */
  chart(bars: readonly Bar[], price: PriceRange, top: number, bottom: number): SceneChart {
    return new SceneChart(this, bars, price, top, bottom);
  }

  #push(shape: Shape, steps: Steps, order: number): void {
    this.items.push({ ...shape, steps: this.#stepsOf(steps), order });
  }

  #stepsOf(steps: Steps): ReadonlySet<number> {
    return new Set(
      steps.split(",").flatMap((part) => {
        const [from = "", to = from] = part.split("-");
        const first = Number(from);
        const last = to === "" ? this.#lastStep : Number(to);
        return Array.from({ length: last - first + 1 }, (_, index) => first + index);
      }),
    );
  }
}

export interface PriceRange {
  min: number;
  max: number;
}

interface CandleBody {
  width: number;
  minHeight: number;
  rx?: number;
}

/** La clase, la mecha y el cuerpo de una vela. */
export function candleShapes(
  x: number,
  y: (price: number) => number,
  [open, high, low, close]: Bar,
  { width, minHeight, rx }: CandleBody,
): { className: string; shapes: Shape[] } {
  const top = y(Math.max(open, close));
  const height = Math.max(minHeight, y(Math.min(open, close)) - top);
  return {
    className: `cand ${close >= open ? "up" : "down"}`,
    shapes: [
      { tag: "line", attributes: { x1: x, x2: x, y1: y(high), y2: y(low), className: "wick" } },
      { tag: "rect", attributes: { x: x - width / 2, y: top, width, height, ...(rx !== undefined && { rx }) } },
    ],
  };
}

export class SceneChart {
  readonly bars: readonly Bar[];
  readonly price: PriceRange;
  readonly top: number;
  readonly bottom: number;
  readonly stepX: number;
  readonly #scene: Scene;

  constructor(scene: Scene, bars: readonly Bar[], price: PriceRange, top: number, bottom: number) {
    this.#scene = scene;
    this.bars = bars;
    this.price = price;
    this.top = top;
    this.bottom = bottom;
    this.stepX = (RIGHT - LEFT) / bars.length;
  }

  readonly x = (index: number): number => LEFT + (index + 0.5) * this.stepX;
  readonly y = (price: number): number =>
    this.bottom - ((price - this.price.min) / (this.price.max - this.price.min)) * (this.bottom - this.top);

  bar(index: number): Bar {
    return at(this.bars, index);
  }

  hline(x1: number, x2: number, price: number, className: string, steps: Steps, order = 0): void {
    this.#scene.add("line", { x1, x2, y1: this.y(price), y2: this.y(price), className }, steps, order);
  }

  box(x1: number, x2: number, high: number, low: number, className: string, steps: Steps, order = 0): void {
    const y = this.y(high);
    this.#scene.add("rect", { x: x1, y, width: x2 - x1, height: this.y(low) - y, className }, steps, order);
  }

  ring(index: number, steps: Steps, order = 0): void {
    const [, high, low] = this.bar(index);
    const y = this.y(high);
    const x = this.x(index) - this.stepX / 2 + 1;
    const size = { width: this.stepX - 2, height: this.y(low) - y + 10 };
    this.#scene.add("rect", { x, y: y - 5, ...size, rx: 4, className: "ring" }, steps, order);
  }

  dot(cx: number, cy: number, steps: Steps, order = 0): void {
    this.#scene.add("circle", { cx, cy, r: 4, className: "dot" }, steps, order);
  }

  /** Un número o una letra dentro de un círculo. */
  marker(cx: number, cy: number, text: string, steps: Steps, order = 0): void {
    const children: Shape[] = [
      { tag: "circle", attributes: { cx, cy, r: 10 } },
      { tag: "text", attributes: { x: cx, y: cy + 4.5, textAnchor: "middle" }, text },
    ];
    this.#scene.group("marker", children, steps, order);
  }

  candle(index: number, steps: Steps, order = 0): void {
    const body = { width: 11, minHeight: 1.5, rx: 1.5 };
    const { className, shapes } = candleShapes(this.x(index), this.y, this.bar(index), body);
    this.#scene.group(className, shapes, steps, order);
  }

  /** Unas velas resaltadas detrás de todo, con su nombre arriba: «3 velas». */
  window(from: number, to: number, text: string, steps: Steps, order = 0): void {
    const x = this.x(from) - this.stepX / 2;
    const size = { width: (to - from + 1) * this.stepX, height: this.bottom - this.top };
    this.#scene.add("rect", { x, y: this.top, ...size, className: "window" }, steps, order);
    this.#scene.label((this.x(from) + this.x(to)) / 2, this.top + 16, text, steps, order, "middle");
  }
}

/** Los datos de las lecciones son fijos: si falta uno, la lección está mal escrita. */
export function at<T>(values: readonly T[], index: number): T {
  const value = values[index];
  if (value === undefined) throw new RangeError(`La lección no tiene el dato ${index}`);
  return value;
}
