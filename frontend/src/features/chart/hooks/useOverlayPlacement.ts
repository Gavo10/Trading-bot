import { type RefObject, useEffect } from "react";
import type { PriceChart } from "../engine/PriceChart";

const PADDING = 12;
const GAP = 8;
const MIN_LEGEND_WIDTH = 200;

type ElementRef = RefObject<HTMLElement | null>;

/**
 * Los botones y la tendencia van pegados a los ejes, que cambian de ancho (EURUSD lleva cinco decimales). La leyenda
 * llega hasta la tendencia y, si no le queda sitio (en un móvil), va debajo.
 */
export function useOverlayPlacement(
  chart: PriceChart | null,
  { card, overlay, status, tools }: { card: ElementRef; overlay: ElementRef; status: ElementRef; tools: ElementRef },
): void {
  useEffect(() => {
    if (!chart || !card.current || !overlay.current || !status.current || !tools.current) return undefined;
    const [cardBox, overlayBox, statusBox, toolsBox] = [card.current, overlay.current, status.current, tools.current];

    const place = () => {
      const right = PADDING + chart.axes.right + GAP;
      toolsBox.style.right = `${right}px`;
      toolsBox.style.bottom = `${PADDING + chart.axes.bottom + GAP}px`;
      toolsBox.style.maxWidth = `${cardBox.clientWidth - right - PADDING}px`;
      statusBox.style.right = `${right}px`;
      const free = cardBox.clientWidth - 20 - (right + statusBox.offsetWidth + PADDING);
      const isNarrow = free < MIN_LEGEND_WIDTH;
      overlayBox.style.top = isNarrow ? `${16 + statusBox.offsetHeight + 6}px` : "";
      overlayBox.style.maxWidth = `${isNarrow ? cardBox.clientWidth - 20 - right : free}px`;
    };

    let frame = 0;
    const schedule = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(place);
    };
    chart.onAxesChange(schedule);
    const observer = new ResizeObserver(schedule);
    observer.observe(cardBox);
    observer.observe(statusBox);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [chart, card, overlay, status, tools]);
}
