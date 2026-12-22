import type { IChartApi } from "lightweight-charts";
import type { TimeScale } from "@/shared/chart/TimeScale";
import type { TradeLevel } from "@/shared/trading/trades";
import type { Placed, TradeLayer } from "./TradeLayer";
import { type BoxEdge, type BoxSpans, moveEdge } from "./boxSpans";

const GRAB_PX = 6;
/** Lo que hay que mover el ratón para que cuente como arrastrar y no como clic. */
const DRAG_PX = 3;

/** Lo que se agarra: un borde del recuadro, que lo alarga o lo acorta, o la línea del SL o del TP, que la sube o la baja. */
export type Grab = { id: string; edge: BoxEdge; level?: never } | { id: string; level: TradeLevel; edge?: never };

/** Lo que el arrastre necesita de la gráfica. `move`: envía el nivel nuevo; true si se aceptó. */
export interface DragHost {
  chart: IChartApi;
  scale: TimeScale;
  spans: BoxSpans;
  layers: ReadonlyMap<string, TradeLayer>;
  priceAt: (y: number) => number | null;
  onPreview: (id: string) => void;
  move: (id: string, level: TradeLevel, price: number) => Promise<boolean>;
}

interface Candidate {
  id: string;
  placed: Placed;
  canMove: boolean;
}

/** Lo más cercano a un punto, a GRAB_PX como mucho. `width`: hasta dónde llega la gráfica sin el eje de precios. */
export function grabAt(candidates: Iterable<Candidate>, { x, y }: { x: number; y: number }, width: number): Grab | null {
  if (x > width) return null;
  let best: (Grab & { distance: number }) | null = null;
  const consider = (grab: Grab, distance: number) => {
    if (distance <= GRAB_PX && (!best || distance < best.distance)) best = { ...grab, distance };
  };
  for (const { id, placed, canMove } of candidates) {
    if (y >= placed.top - GRAB_PX && y <= placed.bottom + GRAB_PX) {
      consider({ id, edge: "start" }, Math.abs(x - placed.x1));
      consider({ id, edge: "end" }, Math.abs(x - placed.x2));
    }
    if (!canMove || x < placed.x1) continue; // a la derecha del recuadro también: los cortos son estrechos
    for (const level of ["sl", "tp"] as const) {
      const levelY = placed[level];
      if (levelY !== null) consider({ id, level }, Math.abs(y - levelY));
    }
  }
  if (!best) return null;
  const { distance: _, ...grab } = best as Grab & { distance: number };
  return grab;
}

const sameGrab = (a: Grab | null, b: Grab | null) => a?.id === b?.id && a?.edge === b?.edge && a?.level === b?.level;

/**
 * Los bordes de los recuadros se arrastran, y con doble clic vuelven a su sitio. Las líneas del SL y del TP de las
 * operaciones abiertas se suben o se bajan, y al soltarlas se envía el precio nuevo a MetaTrader. Los eventos se miran
 * antes que la gráfica (fase de captura): si se agarra algo, la gráfica no se desplaza. Devuelve cómo dejar de escuchar.
 */
export function enableBoxDrag(container: HTMLElement, host: DragHost): () => void {
  const { chart, scale, spans, layers } = host;
  let hover: Grab | null = null;
  let active: (Grab & { fromY: number; isMoved: boolean }) | null = null;

  const pointOf = (event: MouseEvent) => {
    const bounds = container.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  };

  const candidates = function* (): Generator<Candidate> {
    for (const [id, layer] of layers) {
      if (layer.placed) yield { id, placed: layer.placed, canMove: layer.trade.canMove };
    }
  };

  const highlight = (target: Grab | null) => {
    if (sameGrab(hover, target)) return;
    for (const [grab, isOn] of [[hover, false], [target, true]] as const) {
      const layer = grab && layers.get(grab.id);
      if (!layer) continue;
      layer.hotEdge = isOn ? (grab.edge ?? null) : null;
      layer.hotLevel = isOn ? (grab.level ?? null) : null;
      layer.redraw();
    }
    hover = target;
    container.classList.toggle("box-edge", target?.edge !== undefined);
    container.classList.toggle("box-level", target?.level !== undefined);
  };

  const onMove = (event: PointerEvent) => {
    const point = pointOf(event);
    if (!active) {
      if (!event.buttons) highlight(grabAt(candidates(), point, scale.width)); // no mientras se desplaza la gráfica
      return;
    }
    const layer = layers.get(active.id);
    if (!layer) return;
    if (active.level) {
      active.isMoved ||= Math.abs(point.y - active.fromY) >= DRAG_PX;
      const price = active.isMoved ? host.priceAt(point.y) : null;
      if (price === null) return;
      layer.preview = { ...layer.preview, [active.level]: price };
      layer.redraw();
      host.onPreview(active.id);
      return;
    }
    const logical = scale.nearestEdge(point.x);
    const span = logical !== null && moveEdge(spans.of(layer.trade), active.edge, logical, scale.timeline);
    if (!span) return;
    spans.set(active.id, span);
    layer.redraw();
  };

  const onDown = (event: PointerEvent) => {
    const point = pointOf(event);
    const target = event.button === 0 ? grabAt(candidates(), point, scale.width) : null;
    if (!target) return;
    event.stopPropagation();
    event.preventDefault();
    highlight(target);
    active = { ...target, fromY: point.y, isMoved: false };
    chart.applyOptions({ handleScroll: false, handleScale: false });
    container.setPointerCapture(event.pointerId);
  };

  const onMouseDown = (event: MouseEvent) => {
    if (!active) return;
    event.stopPropagation();
    event.preventDefault();
  };

  const onUp = () => {
    if (!active) return;
    const done = active;
    active = null;
    chart.applyOptions({ handleScroll: true, handleScale: true });
    if (done.edge) {
      spans.save();
      return;
    }
    const layer = layers.get(done.id);
    const price = layer?.preview[done.level];
    if (!layer || price === undefined) return;
    if (price === layer.trade[done.level]) {
      undo(layer, done.id);
      return;
    }
    void host.move(done.id, done.level, price).then((isSent) => {
      // Si se envió, la operación llega con su nivel nuevo y se dibuja otra vez; si no, vuelve a donde estaba.
      if (!isSent) undo(layer, done.id);
    });
  };

  const undo = (layer: TradeLayer, id: string) => {
    layer.preview = {};
    layer.redraw();
    host.onPreview(id);
  };

  const onLeave = () => {
    if (!active) highlight(null);
  };

  const onDoubleClick = (event: MouseEvent) => {
    const { x, y } = pointOf(event);
    for (const [id, layer] of layers) {
      const { placed } = layer;
      if (!placed || !spans.isAdjusted(id)) continue;
      const isInside =
        x >= placed.x1 - GRAB_PX &&
        x <= placed.x2 + GRAB_PX &&
        y >= placed.top - GRAB_PX &&
        y <= placed.bottom + GRAB_PX;
      if (!isInside) continue;
      spans.reset(id);
      layer.redraw();
      event.stopPropagation();
      return;
    }
  };

  const abort = new AbortController();
  const capture = { capture: true, signal: abort.signal };
  container.addEventListener("pointermove", onMove, capture);
  container.addEventListener("pointerdown", onDown, capture);
  container.addEventListener("mousedown", onMouseDown, capture);
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"] as const) {
    container.addEventListener(type, onUp, capture);
  }
  container.addEventListener("dblclick", onDoubleClick, capture);
  container.addEventListener("pointerleave", onLeave, { signal: abort.signal });
  return () => abort.abort();
}
