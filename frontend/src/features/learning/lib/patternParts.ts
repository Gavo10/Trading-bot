import type { PatternExample } from "../data/patterns";
import { LEFT, type PriceRange, RIGHT, type Scene, type SceneChart, type Shape, type Steps, WIDTH, at } from "./scene";

// Lo que comparten los dibujos de Pullback, RSI y Ruptura.

/** En qué paso sale cada vela y en qué puesto de ese paso. */
export interface Phases {
  steps: readonly number[];
  orders: readonly number[];
}

/** Cada tramo, de la primera vela a la última, y su paso. Van seguidos y empiezan en la vela 0. */
export function phasesOf(spans: readonly (readonly [first: number, last: number, step: number])[]): Phases {
  const steps: number[] = [];
  const orders: number[] = [];
  for (const [first, last, step] of spans) {
    for (let index = first; index <= last; index += 1) {
      steps.push(step);
      orders.push(index - first);
    }
  }
  return { steps, orders };
}

export function priceRange({ bars, sl, tps, ema20, ema50 }: PatternExample): PriceRange {
  return {
    min: Math.min(...bars.map((bar) => bar[2]), sl, ...ema50) - 0.8,
    max: Math.max(...bars.map((bar) => bar[1]), tps[1], ...ema20) + 0.8,
  };
}

/** Las velas y las dos EMAs, que van saliendo con ellas. */
export function drawSeries(scene: Scene, chart: SceneChart, data: PatternExample, { steps, orders }: Phases): void {
  data.bars.forEach((_, index) => chart.candle(index, `${at(steps, index)}-`, at(orders, index)));
  const averages = [
    { values: data.ema50, className: "ema slow" },
    { values: data.ema20, className: "ema fast" },
  ];
  for (const { values, className } of averages) {
    for (let index = 1; index < values.length; index += 1) {
      const from = { x1: chart.x(index - 1), y1: chart.y(at(values, index - 1)) };
      const to = { x2: chart.x(index), y2: chart.y(at(values, index)) };
      scene.add("line", { ...from, ...to, className }, `${at(steps, index)}-`, at(orders, index));
    }
  }
}

/**
 * Paso 1: la tendencia, el nombre de cada EMA (arriba a la izquierda, donde una tendencia alcista no tiene velas) y la
 * EMA50 de la vela `index` frente a la de 5 antes.
 */
export function drawTrend(scene: Scene, chart: SceneChart, { ema50 }: PatternExample, index: number, order: number): void {
  scene.label(LEFT + 6, chart.top + 18, "Tendencia alcista: solo compras", "1", order, "start", "strong");
  const averages = [
    { name: "EMA20", className: "ema fast" },
    { name: "EMA50", className: "ema slow" },
  ];
  averages.forEach(({ name, className }, position) => {
    const x = LEFT + 6 + position * 100;
    const y = chart.top + 46;
    scene.add("line", { x1: x, x2: x + 14, y1: y - 4.5, y2: y - 4.5, className }, "1-");
    scene.label(x + 18, y, name, "1-");
  });
  const before = index - 5;
  const [from, to] = [chart.x(before), chart.x(index)];
  const level = at(ema50, before);
  chart.hline(from, to, level, "level", "1", order);
  chart.dot(from, chart.y(level), "1", order);
  chart.dot(to, chart.y(at(ema50, index)), "1", order);
  scene.label((from + to) / 2, chart.y(level) + 22, "5 velas", "1", order, "middle");
}

/** Los dos tipos de vela de confirmación, en la columna de la derecha. */
export function drawCandleTypes(scene: Scene, steps: Steps, order: number): void {
  const center = (RIGHT + WIDTH) / 2;
  const box = { x: RIGHT + 6, y: 14, width: WIDTH - RIGHT - 10, height: 196, rx: 6, className: "legend-box" };
  scene.add("rect", box, steps, order);
  /** En píxeles: la mecha, de `high` a `low`, y el cuerpo, de `top` a `bottom`. */
  const candle = (x: number, direction: "up" | "down", [high, top, bottom, low]: [number, number, number, number]) => {
    const shapes: Shape[] = [
      { tag: "line", attributes: { x1: x, x2: x, y1: high, y2: low, className: "wick" } },
      { tag: "rect", attributes: { x: x - 6, y: top, width: 12, height: bottom - top, rx: 1.5 } },
    ];
    scene.group(`cand ${direction}`, shapes, steps, order);
  };
  candle(center - 12, "down", [38, 44, 68, 74]);
  candle(center + 12, "up", [30, 36, 76, 80]);
  scene.label(center, 104, "Envolvente", steps, order, "middle", "strong");
  candle(center, "up", [126, 130, 140, 174]);
  scene.label(center, 198, "Martillo", steps, order, "middle", "strong");
}

/** El riesgo y el recorrido hasta TP3, en el paso `step`, detrás de todo. */
export function drawTradeBack(chart: SceneChart, data: PatternExample, step: number): void {
  const x = chart.x(data.confirm);
  chart.box(x, RIGHT, data.entry, data.sl, "risk", `${step}`);
  chart.box(x, RIGHT, chart.price.max, data.entry, "reward", `${step}-`);
}

/** La entrada, el SL y los TP, en el paso `step`, y en el siguiente, el SL que sube hasta que el precio lo toca. */
export function drawTrade(scene: Scene, chart: SceneChart, data: PatternExample, step: number): void {
  const x = chart.x(data.confirm);
  const side = RIGHT + 6;
  chart.dot(x, chart.y(data.entry), `${step - 1}-`, 1);
  chart.hline(x, RIGHT, data.entry, "entry", `${step}-`);
  chart.hline(x, RIGHT, data.sl, "sl", `${step}`, 1);
  // El que no cabe en la escala, en el borde de arriba
  const levels = data.tps.map((price) => (price > chart.price.max ? chart.top + 2 : chart.y(price)));
  levels.forEach((y, index) => {
    scene.add("line", { x1: x, x2: RIGHT, y1: y, y2: y, className: "tp" }, `${step}-`, 2 + index);
  });
  scene.label(side, chart.y(data.entry) + 4, "Entrada", `${step}-`, 0, "start", "strong");
  scene.label(side, chart.y(data.sl) + 4, "SL · −1R", `${step}`, 1);
  ["TP1 · 1R", "TP2 · 2R", "TP3 · 5R ↑"].forEach((text, index) => {
    scene.label(side, Math.max(at(levels, index) + 4, chart.top + 14), text, `${step}-`, 2 + index);
  });
  drawStops(scene, chart, data, `${step + 1}`);
}

/** El SL vigente en cada vela: un tramo por cada valor y un salto al cambiar. */
function drawStops(scene: Scene, chart: SceneChart, data: PatternExample, step: Steps): void {
  const { confirm, sl, entry, tps, stops, touch, exit } = data;
  const start = confirm + 1;
  const leftOf = (index: number) => chart.x(index) - chart.stepX / 2;
  const rightOf = (index: number) => chart.x(index) + chart.stepX / 2;
  chart.hline(chart.x(confirm), leftOf(start), sl, "sl", step);
  let from = start;
  stops.forEach((stop, position) => {
    const next = stops[position + 1];
    if (next === stop) return;
    const index = start + position;
    const x = rightOf(index);
    chart.hline(leftOf(from), x, stop, "sl", step, from - start);
    if (next !== undefined) {
      scene.add("line", { x1: x, x2: x, y1: chart.y(stop), y2: chart.y(next), className: "sl" }, step, index + 1 - start);
    }
    from = index + 1;
  });

  // 1 y 2, encima de la vela que toca TP1 y TP2; 3, el primer paso del trailing tras TP2 (o el primero que haya);
  // 4, debajo de la vela que toca el SL.
  touch.forEach((index, position) => {
    chart.marker(chart.x(index), chart.y(chart.bar(index)[1]) - 16, `${position + 1}`, step, index - start);
  });
  const trailed = stops.flatMap((stop, position) =>
    [sl, entry, tps[0]].includes(stop) ? [] : { index: start + position, stop },
  );
  const trailing = trailed.find(({ index }) => index > touch[1]) ?? at(trailed, 0);
  chart.marker(leftOf(trailing.index), chart.y(trailing.stop) + 16, "3", step, trailing.index - start);
  chart.marker(chart.x(exit), chart.y(chart.bar(exit)[2]) + 18, "4", step, exit - start);
}
