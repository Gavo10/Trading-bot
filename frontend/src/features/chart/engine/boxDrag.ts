import type { IChartApi } from "lightweight-charts";
import type { TimeScale } from "@/shared/chart/TimeScale";
import type { TradeLayer } from "./TradeLayer";
import { type BoxEdge, type BoxSpans, moveEdge } from "./boxSpans";

const GRAB_PX = 6;

interface Grab {
  id: string;
  edge: BoxEdge;
}

/**
 * Los bordes de los recuadros se arrastran, y con doble clic vuelven a su sitio. Los eventos se miran antes que la
 * gráfica (fase de captura): si se agarra un borde, la gráfica no se desplaza. Devuelve cómo dejar de escuchar.
 */
export function enableBoxDrag(
  container: HTMLElement,
  chart: IChartApi,
  scale: TimeScale,
  spans: BoxSpans,
  layers: ReadonlyMap<string, TradeLayer>,
): () => void {
  let hover: Grab | null = null;
  let active: Grab | null = null;

  const pointOf = (event: MouseEvent) => {
    const bounds = container.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  };

  const edgeAt = ({ x, y }: { x: number; y: number }): Grab | null => {
    if (x > scale.width) return null; // encima del eje de precios
    let best: (Grab & { distance: number }) | null = null;
    for (const [id, { placed }] of layers) {
      if (!placed || y < placed.top - GRAB_PX || y > placed.bottom + GRAB_PX) continue;
      for (const [edge, edgeX] of [["start", placed.x1], ["end", placed.x2]] as const) {
        const distance = Math.abs(x - edgeX);
        if (distance <= GRAB_PX && (!best || distance < best.distance)) best = { id, edge, distance };
      }
    }
    return best;
  };

  const highlight = (target: Grab | null) => {
    if (hover?.id === target?.id && hover?.edge === target?.edge) return;
    for (const [grab, edge] of [[hover, null], [target, target?.edge ?? null]] as const) {
      const layer = grab && layers.get(grab.id);
      if (!layer) continue;
      layer.hotEdge = edge;
      layer.redraw();
    }
    hover = target;
    container.classList.toggle("box-edge", target !== null);
  };

  const onMove = (event: PointerEvent) => {
    const point = pointOf(event);
    if (!active) {
      if (!event.buttons) highlight(edgeAt(point)); // no mientras se desplaza la gráfica
      return;
    }
    const layer = layers.get(active.id);
    const logical = scale.nearestEdge(point.x);
    const span = layer && logical !== null && moveEdge(spans.of(layer.trade), active.edge, logical, scale.timeline);
    if (!span) return;
    spans.set(active.id, span);
    layer.redraw();
  };

  const onDown = (event: PointerEvent) => {
    const target = event.button === 0 ? edgeAt(pointOf(event)) : null;
    if (!target) return;
    event.stopPropagation();
    event.preventDefault();
    highlight(target);
    active = target;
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
    active = null;
    chart.applyOptions({ handleScroll: true, handleScale: true });
    spans.save();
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
