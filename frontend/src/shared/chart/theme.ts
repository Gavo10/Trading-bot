import { ColorType, CrosshairMode, type DeepPartial, type IChartApi, type ISeriesApi, type TimeChartOptions } from "lightweight-charts";
import { cssColor } from "./canvas";

/** Lo común de las gráficas de velas. `timeScale`: lo propio de cada una. */
export const chartOptions = (timeScale: DeepPartial<TimeChartOptions["timeScale"]>): DeepPartial<TimeChartOptions> => ({
  autoSize: true,
  crosshair: { mode: CrosshairMode.Normal },
  timeScale: { timeVisible: true, secondsVisible: false, ...timeScale },
  layout: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif' },
});

export function applyChartTheme(chart: IChartApi, candles: ISeriesApi<"Candlestick">): void {
  const axis = cssColor("--axis");
  const grid = { color: cssColor("--grid") };
  const [up, down] = [cssColor("--up"), cssColor("--down")];
  chart.applyOptions({
    layout: {
      background: { type: ColorType.Solid, color: cssColor("--surface-1") },
      textColor: cssColor("--text-secondary"),
    },
    grid: { vertLines: grid, horzLines: grid },
    rightPriceScale: { borderColor: axis },
    timeScale: { borderColor: axis },
  });
  candles.applyOptions({ upColor: up, downColor: down, wickUpColor: up, wickDownColor: down });
}
