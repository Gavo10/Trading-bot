import type { IChartApi } from "lightweight-charts";
import type { Timeline } from "./timeline";

/** De horas a píxeles. La escala de tiempo es lineal, pero la librería solo convierte posiciones enteras. */
export class TimeScale {
  readonly timeline: Timeline;
  readonly #chart: IChartApi;

  constructor(chart: IChartApi, timeline: Timeline) {
    this.#chart = chart;
    this.timeline = timeline;
  }

  get width(): number {
    return this.#chart.timeScale().width();
  }

  /** El píxel de una posición lógica, que puede caer dentro de una vela. */
  at(logical: number): number | null {
    const scale = this.#scale();
    return scale && scale.origin + logical * scale.spacing;
  }

  /** El centro de la vela de esa hora. */
  center(time: number): number | null {
    const logical = this.timeline.toLogical(time);
    return logical === null ? null : this.at(logical);
  }

  /** El borde izquierdo de la vela de esa hora. */
  edge(time: number): number | null {
    const scale = this.#scale();
    const center = this.center(time);
    return scale && center !== null ? center - scale.spacing / 2 : null;
  }

  /** La vela cuyo borde izquierdo queda más cerca de `x`. */
  nearestEdge(x: number): number | null {
    const scale = this.#scale();
    return scale ? Math.round((x - scale.origin) / scale.spacing + 0.5) : null;
  }

  #scale(): { origin: number; spacing: number } | null {
    const timeScale = this.#chart.timeScale();
    const origin = timeScale.logicalToCoordinate(0 as never);
    const next = timeScale.logicalToCoordinate(1 as never);
    return origin === null || next === null ? null : { origin, spacing: next - origin };
  }
}
