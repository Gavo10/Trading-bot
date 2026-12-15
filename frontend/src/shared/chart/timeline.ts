import type { Candle } from "@/shared/api/contract";

/** Las horas de las velas cargadas y su posición lógica en la gráfica (el índice de cada una). */
export class Timeline {
  #times: number[] = [];
  #step = 60;

  reset(bars: readonly Candle[], step: number): void {
    this.#times = bars.map((bar) => bar.time);
    this.#step = step;
  }

  append(time: number): void {
    const last = this.#times.at(-1);
    if (last === undefined || time > last) this.#times.push(time);
  }

  prepend(bars: readonly Candle[]): void {
    this.#times = [...bars.map((bar) => bar.time), ...this.#times];
  }

  get length(): number {
    return this.#times.length;
  }

  get first(): number | null {
    return this.#times[0] ?? null;
  }

  get step(): number {
    return this.#step;
  }

  /** Puede caer entre dos velas, y antes de la primera o después de la última sigue al paso de la temporalidad. */
  toLogical(time: number): number | null {
    const times = this.#times;
    const last = times.length - 1;
    const [first, end] = [times[0], times[last]];
    if (first === undefined || end === undefined) return null;
    if (time <= first) return (time - first) / this.#step;
    if (time >= end) return last + (time - end) / this.#step;
    let low = 0;
    let high = last;
    while (low < high) {
      const middle = (low + high) >> 1;
      if ((times[middle] ?? end) < time) low = middle + 1;
      else high = middle;
    }
    const [before, after] = [times[high - 1] ?? first, times[high] ?? end];
    return high - 1 + (time - before) / (after - before);
  }

  /** `logical` entero. */
  toTime(logical: number): number | null {
    const last = this.#times.length - 1;
    const [first, end] = [this.#times[0], this.#times[last]];
    if (first === undefined || end === undefined) return null;
    if (logical < 0) return first + logical * this.#step;
    return this.#times[logical] ?? end + (logical - last) * this.#step;
  }
}
