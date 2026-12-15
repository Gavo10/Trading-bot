import type { PublicZone } from "@/shared/api/contract";
import { SIDE_ARROW, ZONE_LABELS } from "@/shared/trading/names";
import { Layer } from "@/shared/chart/Layer";
import type { TimeScale } from "@/shared/chart/TimeScale";
import { type Box, type CanvasTarget, LABEL_FONT, cssColor, overlaps, withAlpha } from "@/shared/chart/canvas";

const LABEL_HEIGHT = 12;

/**
 * Order Blocks (morado, borde continuo) y FVG (blanco o gris, borde discontinuo), desde la vela donde empiezan hasta el
 * borde derecho; las que ya terminaron (`end`), más tenues. Debajo de las velas y de las operaciones.
 */
export class ZonesLayer extends Layer {
  readonly #scale: TimeScale;
  readonly #reserved: () => Box[];
  #zones: readonly PublicZone[] = [];
  #placed: { zone: PublicZone; box: Box }[] = [];
  #colors = { ob: "", fvg: "", text: "" };

  /** `reserved`: dónde no poner etiquetas. */
  constructor(scale: TimeScale, reserved: () => Box[]) {
    super([{ zOrder: "bottom", draw: (target) => this.#draw(target) }]);
    this.#scale = scale;
    this.#reserved = reserved;
    this.applyTheme();
  }

  applyTheme(): void {
    this.#colors = { ob: cssColor("--zone-ob"), fvg: cssColor("--zone-fvg"), text: cssColor("--text-secondary") };
    this.redraw();
  }

  setZones(zones: readonly PublicZone[]): void {
    this.#zones = zones;
    this.redraw();
  }

  protected place(): void {
    const { series } = this;
    const right = this.#scale.width;
    this.#placed = this.#zones.flatMap((zone) => {
      const x1 = this.#scale.edge(zone.start);
      const end = zone.end === null ? right : this.#scale.edge(zone.end);
      const top = series?.priceToCoordinate(zone.top) ?? null;
      const bottom = series?.priceToCoordinate(zone.bottom) ?? null;
      if (x1 === null || end === null || top === null || bottom === null) return [];
      const x2 = zone.end === null ? end : Math.max(end, x1 + 2);
      if (x2 < 0 || x1 > right) return [];
      return { zone, box: { left: x1, right: x2, top: Math.min(top, bottom), bottom: Math.max(top, bottom) } };
    });
  }

  #draw(target: CanvasTarget): void {
    if (!this.#placed.length) return;
    target.useBitmapCoordinateSpace(({ context, horizontalPixelRatio: h, verticalPixelRatio: v }) => {
      for (const { zone, box } of this.#placed) {
        const isBlock = zone.kind === "ob";
        const [left, top] = [Math.round(box.left * h), Math.round(box.top * v)];
        const width = Math.max(1, Math.round(box.right * h) - left);
        const height = Math.max(1, Math.round(box.bottom * v) - top);
        const color = this.#colors[zone.kind];
        context.fillStyle = withAlpha(color, zone.end !== null ? 0.05 : isBlock ? 0.16 : 0.09);
        context.fillRect(left, top, width, height);
        if (zone.end !== null) continue;
        const line = Math.max(1, Math.round(h));
        context.lineWidth = line;
        context.strokeStyle = withAlpha(color, isBlock ? 0.75 : 0.6);
        context.setLineDash(isBlock ? [] : [4 * h, 3 * h]);
        context.strokeRect(left + line / 2, top + line / 2, Math.max(0, width - line), Math.max(0, height - line));
      }
      context.setLineDash([]);
    });
    target.useMediaCoordinateSpace(({ context }) => this.#drawLabels(context));
  }

  /** «OB ▲» arriba a la izquierda de cada zona, o a la derecha si empieza fuera de la pantalla. Primero las recientes. */
  #drawLabels(context: CanvasRenderingContext2D): void {
    context.font = `600 ${LABEL_FONT}`;
    context.textBaseline = "top";
    context.fillStyle = this.#colors.text;
    const taken = this.#reserved();
    for (const { zone, box } of this.#placed.toReversed()) {
      const text = `${ZONE_LABELS[zone.kind]} ${SIDE_ARROW[zone.side]}`;
      const width = context.measureText(text).width;
      const left = box.left >= 0 ? box.left + 4 : box.right - width - 6;
      const top = Math.max(box.top, 0) + 2;
      const fits =
        zone.end === null &&
        Math.min(box.bottom, top + LABEL_HEIGHT) - top >= LABEL_HEIGHT - 1 &&
        left >= box.left &&
        left + width <= box.right - 2;
      const label = { left: left - 3, right: left + width + 3, top: top - 1, bottom: top + LABEL_HEIGHT };
      if (!fits || taken.some((other) => overlaps(other, label))) continue;
      taken.push(label);
      context.fillText(text, left, top);
    }
  }
}
