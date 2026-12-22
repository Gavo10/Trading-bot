import { STORAGE_KEYS, readJson, writeText } from "@/shared/lib/storage";
import type { ChartTrade } from "@/shared/trading/trades";
import type { Timeline } from "@/shared/chart/timeline";

export type BoxEdge = "start" | "end";

export interface Span {
  start: number;
  end: number;
}

const KEEP_MS = 7 * 86_400_000;

type SavedSpan = Span & { at: number };
const isSavedSpan = (value: unknown): value is SavedSpan =>
  typeof value === "object" &&
  value !== null &&
  ["start", "end", "at"].every((key) => typeof (value as Record<string, unknown>)[key] === "number");

/** Los recuadros que el usuario ha estirado. Se guardan como horas, así valen en todas las temporalidades. */
export class BoxSpans {
  readonly #saved: Map<string, SavedSpan>;

  constructor(now = Date.now()) {
    const saved = Object.entries(readJson(STORAGE_KEYS.boxes) ?? {}) as [string, unknown][];
    this.#saved = new Map(
      saved.filter((entry): entry is [string, SavedSpan] => isSavedSpan(entry[1]) && entry[1].at > now - KEEP_MS),
    );
  }

  of(trade: Pick<ChartTrade, "id" | "start" | "end">): Span {
    return this.#saved.get(trade.id) ?? trade;
  }

  isAdjusted(id: string): boolean {
    return this.#saved.has(id);
  }

  set(id: string, span: Span): void {
    this.#saved.set(id, { ...span, at: Date.now() });
  }

  reset(id: string): void {
    this.#saved.delete(id);
    this.save();
  }

  save(): void {
    writeText(STORAGE_KEYS.boxes, JSON.stringify(Object.fromEntries(this.#saved)));
  }
}

/** El recuadro con un borde llevado a la vela `logical`, sin que quede con menos de una vela. */
export function moveEdge(span: Span, edge: BoxEdge, logical: number, timeline: Timeline): Span | null {
  const start = timeline.toLogical(span.start);
  const end = timeline.toLogical(span.end);
  if (start === null || end === null) return null;
  const target = edge === "start" ? Math.min(logical, Math.ceil(end) - 1) : Math.max(logical, Math.floor(start) + 1);
  const time = timeline.toTime(target);
  if (time === null) return null;
  return edge === "start" ? { start: time, end: span.end } : { start: span.start, end: time };
}
