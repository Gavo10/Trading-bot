import {
  CandlestickSeries,
  type CreatePriceLineOptions,
  type IChartApi,
  type ISeriesApi,
  LineStyle,
  type MouseEventParams,
  type Time,
  createChart,
} from "lightweight-charts";
import type { Candle, ChartLevels, HistoryMessage, PublicZone, WatchItem } from "@/shared/api/contract";
import { type Store, createStore } from "@/shared/lib/store";
import { SIDE_ARROW } from "@/shared/trading/names";
import { timeframeSeconds } from "@/shared/trading/timeframes";
import type { ChartTrade, MoveLevel, TradeLevel } from "@/shared/trading/trades";
import { FibonacciLayer } from "@/shared/chart/FibonacciLayer";
import { PriceLines } from "@/shared/chart/PriceLines";
import { TimeScale } from "@/shared/chart/TimeScale";
import { applyChartTheme, chartOptions } from "@/shared/chart/theme";
import { toSeriesBar, toSeriesData } from "@/shared/chart/seriesData";
import { Timeline } from "@/shared/chart/timeline";
import { type FetchOlder, OlderBars } from "./OlderBars";
import { TradeLayer } from "./TradeLayer";
import { ZonesLayer } from "./ZonesLayer";
import { enableBoxDrag } from "./boxDrag";
import { BoxSpans } from "./boxSpans";
import { type Box, cssColor } from "@/shared/chart/canvas";

const VISIBLE_BARS = 150;
const MARGIN_BARS = 5;

/** Lo que enseña la leyenda: la vela en formación o lo que haya bajo el cursor. */
export interface Legend {
  bar: Candle | null;
  zones: readonly PublicZone[];
}

/** Un nivel soltado en la gráfica. `from`: el que tiene ahora la posición. */
export interface DroppedLevel {
  level: TradeLevel;
  name: string;
  price: number;
  from: number | null;
}

/** El SL, el TP o los dos de una operación, soltados en la gráfica, que esperan a que se confirmen juntos. */
export interface PendingLevel {
  id: string;
  levels: readonly DroppedLevel[];
  isSending: boolean;
}

/** La gráfica de precio con todas sus capas. React solo le pasa datos: cada precio llega aquí sin volver a dibujar nada más. */
export class PriceChart {
  readonly legend: Store<Legend> = createStore<Legend>({ bar: null, zones: [] });
  readonly note: Store<string>;
  readonly pending: Store<PendingLevel | null> = createStore<PendingLevel | null>(null);
  readonly #container: HTMLElement;
  readonly #chart: IChartApi;
  readonly #candles: ISeriesApi<"Candlestick">;
  readonly #timeline = new Timeline();
  readonly #scale: TimeScale;
  readonly #older: OlderBars;
  readonly #spans = new BoxSpans();
  readonly #zonesLayer: ZonesLayer;
  readonly #fibonacciLayer: FibonacciLayer;
  readonly #tradeLayers = new Map<string, TradeLayer>();
  readonly #tradeLines = new Map<string, PriceLines>();
  readonly #watchLines: PriceLines;
  readonly #levelLines: PriceLines;
  readonly #stopDrag: () => void;
  #digits = 2;
  #moveLevel: MoveLevel | null = null;
  #lastBar: Candle | null = null;
  #zones: readonly PublicZone[] = [];
  #hover: Legend | null = null;
  /** Con el Panel oculto la gráfica no mide nada y no se puede encuadrar: se hace al verse. */
  #isCenterPending = false;

  /** `overlays`: lo que hay encima de la gráfica, para no poner etiquetas debajo. */
  constructor(container: HTMLElement, overlays: () => readonly Element[], fetchOlder: FetchOlder) {
    this.#container = container;
    this.#chart = createChart(container, chartOptions({ rightOffset: MARGIN_BARS }));
    this.#candles = this.#chart.addSeries(CandlestickSeries, { borderVisible: false });
    this.#scale = new TimeScale(this.#chart, this.#timeline);
    const reserved = () => this.#boxesOf(overlays());
    this.#zonesLayer = new ZonesLayer(this.#scale, reserved);
    this.#fibonacciLayer = new FibonacciLayer(this.#scale, reserved);
    this.#candles.attachPrimitive(this.#zonesLayer); // por orden: zonas, Fibonacci y, encima, las operaciones
    this.#candles.attachPrimitive(this.#fibonacciLayer);
    this.#watchLines = new PriceLines(this.#candles);
    this.#levelLines = new PriceLines(this.#candles);
    this.#older = new OlderBars(this.#chart, this.#candles, this.#timeline, fetchOlder);
    this.note = this.#older.note;
    this.#stopDrag = enableBoxDrag(container, {
      chart: this.#chart,
      scale: this.#scale,
      spans: this.#spans,
      layers: this.#tradeLayers,
      priceAt: (y) => {
        const price = this.#candles.coordinateToPrice(y);
        return price === null ? null : Number(price.toFixed(this.#digits));
      },
      onPreview: (id) => {
        const layer = this.#tradeLayers.get(id);
        if (layer) this.#tradeLines.get(id)?.replace(tradeLabels(layer.shown));
      },
      grabLevel: (id) => {
        // El SL y el TP de la misma operación se confirman juntos; los de otra descartan lo pendiente.
        if (this.pending.get()?.id !== id) this.cancelLevel();
      },
      drop: (id, level, price) => {
        const trade = this.#tradeLayers.get(id)?.trade;
        if (!trade) return;
        const name = level === "sl" ? "SL" : trade.tpName;
        const others = this.#pendingOf(id).filter((item) => item.level !== level);
        const levels = [...others, { level, name, price, from: trade[level] }].toSorted((a, b) =>
          a.level.localeCompare(b.level),
        );
        this.pending.set({ id, levels, isSending: false });
      },
      undo: (id, level) => {
        const levels = this.#pendingOf(id).filter((item) => item.level !== level);
        this.pending.set(levels.length ? { id, levels, isSending: false } : null);
        this.#showPending(id);
      },
    });
    this.#chart.subscribeCrosshairMove(this.#onCrosshair);
    this.#chart.timeScale().subscribeSizeChange(() => {
      if (this.#isCenterPending) this.center();
    });
    this.applyTheme();
  }

  destroy(): void {
    this.#older.stop();
    this.#stopDrag();
    this.#chart.remove();
  }

  // ---------- Velas ----------

  load(history: HistoryMessage): void {
    const { digits, bars, timeframe } = history;
    this.#digits = digits;
    this.#candles.applyOptions({ priceFormat: { type: "price", precision: digits, minMove: 1 / 10 ** digits } });
    this.#timeline.reset(bars, timeframeSeconds(timeframe));
    this.#candles.setData(toSeriesData(bars));
    this.#lastBar = bars.at(-1) ?? null;
    this.#hover = null;
    this.center();
    this.#older.restart(history);
    this.#updateLegend();
  }

  update(bars: readonly Candle[]): void {
    for (const bar of bars) {
      this.#candles.update(toSeriesBar(bar));
      this.#timeline.append(bar.time);
    }
    this.#lastBar = bars.at(-1) ?? this.#lastBar;
    this.#updateLegend();
  }

  /** Las últimas velas, con el zoom y el eje de precios del principio. */
  center(): void {
    this.#isCenterPending = this.#container.clientWidth === 0;
    if (this.#isCenterPending) return;
    this.#chart.priceScale("right").applyOptions({ autoScale: true });
    const count = this.#timeline.length;
    if (count) this.#chart.timeScale().setVisibleLogicalRange({ from: count - VISIBLE_BARS, to: count + MARGIN_BARS });
  }

  // ---------- Capas ----------

  setZones(zones: readonly PublicZone[]): void {
    this.#zones = zones;
    this.#zonesLayer.setZones(zones);
    if (this.#hover) this.#hover.zones = this.#hover.zones.filter((zone) => zones.includes(zone));
    this.#updateLegend();
  }

  setWatched(items: readonly WatchItem[]): void {
    this.#watchLines.replace(
      items.flatMap((item) =>
        item.level === null
          ? []
          : {
              price: item.level,
              color: cssColor(item.side === "long" ? "--up" : "--down"),
              lineWidth: 1,
              lineStyle: LineStyle.Dashed,
              lineVisible: true,
              axisLabelVisible: true,
              title: `${item.name} ${SIDE_ARROW[item.side]}`,
            },
      ),
    );
  }

  setLevels({ sr, fib }: ChartLevels): void {
    this.#levelLines.replace(
      sr.map((level) => {
        const isSupport = level.role === "support";
        return {
          price: level.price,
          color: cssColor(isSupport ? "--up" : "--down"),
          lineWidth: 1,
          lineStyle: LineStyle.Solid,
          lineVisible: true,
          axisLabelVisible: true,
          title: `${isSupport ? "S" : "R"} ×${level.touches}`,
        };
      }),
    );
    this.#fibonacciLayer.setFibonacci(fib, (price) => price.toFixed(this.#digits));
  }

  /** Solo se vuelve a dibujar la operación que haya cambiado. */
  setTrades(trades: readonly ChartTrade[]): void {
    const wanted = new Map(trades.map((trade) => [trade.id, trade]));
    const pending = this.pending.get();
    if (pending && !pending.isSending && !wanted.get(pending.id)?.canMove) this.pending.set(null);
    for (const [id, layer] of this.#tradeLayers) {
      if (JSON.stringify(wanted.get(id)) === JSON.stringify(layer.trade)) continue;
      this.#candles.detachPrimitive(layer);
      this.#tradeLayers.delete(id);
      this.#tradeLines.get(id)?.replace([]);
      this.#tradeLines.delete(id);
    }
    for (const trade of trades) if (!this.#tradeLayers.has(trade.id)) this.#drawTrade(trade);
    // Lo que sigue pendiente se ve donde se soltó aunque la operación se haya dibujado otra vez.
    const still = this.pending.get();
    if (still) this.#showPending(still.id);
  }

  /** Decimales de los precios del símbolo. */
  get digits(): number {
    return this.#digits;
  }

  /** Envía juntos el SL y el TP pendientes. Si no se aceptan, las líneas vuelven a donde estaban. */
  async confirmLevel(): Promise<void> {
    const pending = this.pending.get();
    if (!pending || pending.isSending) return;
    this.pending.set({ ...pending, isSending: true });
    const levels = Object.fromEntries(pending.levels.map(({ level, price }) => [level, price]));
    const isSent = (await this.#moveLevel?.(pending.id, levels)) ?? false;
    if (this.pending.get()?.id !== pending.id) return;
    this.pending.set(null);
    // Si se envió, la operación llega con sus niveles nuevos y se dibuja otra vez.
    if (!isSent) this.#showPending(pending.id);
  }

  /** Descarta lo pendiente: las líneas vuelven a donde estaban. */
  cancelLevel(): void {
    const pending = this.pending.get();
    if (!pending || pending.isSending) return;
    this.pending.set(null);
    this.#showPending(pending.id);
  }

  #pendingOf(id: string): readonly DroppedLevel[] {
    const pending = this.pending.get();
    return pending?.id === id ? pending.levels : [];
  }

  /** Dibuja la operación con sus niveles pendientes, o con los suyos si no hay. */
  #showPending(id: string): void {
    const layer = this.#tradeLayers.get(id);
    if (!layer) return;
    const preview = Object.fromEntries(this.#pendingOf(id).map(({ level, price }) => [level, price]));
    if (JSON.stringify(preview) === JSON.stringify(layer.preview)) return;
    layer.preview = preview;
    layer.redraw();
    this.#tradeLines.get(id)?.replace(tradeLabels(layer.shown));
  }

  #drawTrade(trade: ChartTrade): void {
    const layer = new TradeLayer(trade, this.#scale, this.#spans);
    this.#candles.attachPrimitive(layer);
    this.#tradeLayers.set(trade.id, layer);
    const lines = new PriceLines(this.#candles);
    lines.replace(tradeLabels(trade));
    this.#tradeLines.set(trade.id, lines);
  }

  /** Quién envía el SL o el TP que se suelta en la gráfica. Sin él, las líneas no se pueden arrastrar a ningún sitio. */
  setLevelMover(move: MoveLevel | null): void {
    this.#moveLevel = move;
  }

  /** Si la operación no se ve entera, desplaza la gráfica hasta ella. */
  revealTrade(id: string): void {
    const trade = this.#tradeLayers.get(id)?.trade;
    const timeScale = this.#chart.timeScale();
    const range = timeScale.getVisibleLogicalRange();
    if (!trade || !range) return;
    const span = this.#spans.of(trade);
    const start = this.#timeline.toLogical(span.start);
    const end = this.#timeline.toLogical(span.end);
    if (start === null || end === null) return;
    const index = Math.max(0, Math.round(start));
    if (index >= range.from && index + Math.max(1, end - start) <= range.to) return;
    const width = range.to - range.from;
    if (index > this.#timeline.length - width * 0.7) timeScale.scrollToRealTime();
    else timeScale.setVisibleLogicalRange({ from: index - width * 0.3, to: index + width * 0.7 });
  }

  // ---------- Aspecto ----------

  /** Los colores de las líneas se toman al crearlas: quien las pone debe volver a ponerlas después. */
  applyTheme(): void {
    applyChartTheme(this.#chart, this.#candles);
    this.#zonesLayer.applyTheme();
    this.#fibonacciLayer.applyTheme();
    this.setTrades([]);
  }

  /** Lo que ocupan los ejes: los botones y los recuadros de encima van pegados a ellos. */
  get axes(): { right: number; bottom: number } {
    return { right: this.#chart.priceScale("right").width(), bottom: this.#chart.timeScale().height() };
  }

  onAxesChange(listener: () => void): void {
    this.#chart.timeScale().subscribeSizeChange(listener);
    this.#chart.timeScale().subscribeVisibleLogicalRangeChange(listener);
  }

  // ---------- Cursor ----------

  #onCrosshair = (event: MouseEventParams<Time>): void => {
    const price = event.point && this.#candles.coordinateToPrice(event.point.y);
    const time = event.time as number | undefined;
    if (time === undefined || price === undefined) {
      this.#hover = null;
    } else {
      const bar = (event.seriesData.get(this.#candles) ?? null) as Candle | null;
      this.#hover = { bar, zones: price === null ? [] : zonesAt(this.#zones, time, this.#timeline.step, price) };
    }
    this.#updateLegend();
  };

  #updateLegend(): void {
    const bar = this.#hover?.bar && this.#hover.bar.time !== this.#lastBar?.time ? this.#hover.bar : this.#lastBar;
    this.legend.set({ bar, zones: this.#hover?.zones ?? [] });
  }

  #boxesOf(elements: readonly Element[]): Box[] {
    const pane = this.#container.getBoundingClientRect();
    return elements.map((element) => {
      const { left, right, top, bottom } = element.getBoundingClientRect();
      return { left: left - pane.left, right: right - pane.left, top: top - pane.top, bottom: bottom - pane.top };
    });
  }
}

/** Las zonas en las que cae un precio durante la vela que empieza en `time`, las recientes primero. */
export function zonesAt(zones: readonly PublicZone[], time: number, step: number, price: number): PublicZone[] {
  return zones
    .filter(
      (zone) =>
        zone.start < time + step &&
        (zone.end === null || zone.end > time) &&
        price >= zone.bottom &&
        price <= zone.top,
    )
    .toReversed();
}

/** Solo la etiqueta de cada nivel en el eje de precios, sin línea. */
function tradeLabels(trade: ChartTrade): CreatePriceLineOptions[] {
  const label = (price: number, color: string, title: string) => ({
    price,
    color: cssColor(color),
    title,
    lineVisible: false,
    axisLabelVisible: true,
  });
  return [
    label(trade.entry, "--text-primary", trade.side === "long" ? "Largo" : "Corto"),
    ...trade.targets.map(({ name, price }) => label(price, "--up", name)),
    ...(trade.tp === null ? [] : [label(trade.tp, "--up", trade.tpName)]),
    ...(trade.sl === null ? [] : [label(trade.sl, "--down", "SL")]),
  ];
}
