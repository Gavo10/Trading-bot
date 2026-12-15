import type { IPrimitivePaneRenderer } from "lightweight-charts";

export type CanvasTarget = Parameters<IPrimitivePaneRenderer["draw"]>[0];

export interface Box {
  left: number;
  right: number;
  top: number;
  bottom: number;
}

export const overlaps = (a: Box, b: Box): boolean =>
  a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;

export const LABEL_FONT = '10px system-ui, -apple-system, "Segoe UI", sans-serif';

export const cssColor = (name: string): string =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/** «#257de0» -> «rgba(37, 125, 224, 0.16)» */
export function withAlpha(hex: string, alpha: number): string {
  const value = Number.parseInt(hex.slice(1), 16);
  return `rgba(${(value >> 16) & 255}, ${(value >> 8) & 255}, ${value & 255}, ${alpha})`;
}
