import { type RefObject, useEffect, useState } from "react";
import type { TradeBarsResponse } from "@/shared/api/contract";
import { useColorScheme } from "@/shared/chart/useColorScheme";
import { TradeChart } from "../engine/TradeChart";
import type { TradeClock } from "../lib/tradeClock";
import type { TradeView } from "../lib/tradeView";

interface Shown {
  position: number;
  data: TradeBarsResponse | null;
  view: TradeView;
  digits: number | undefined;
  clock: TradeClock;
}

/** Crea la gráfica de una operación en `container` y la mantiene al día. */
export function useTradeChart(container: RefObject<HTMLElement | null>, shown: Shown): TradeChart | null {
  const { position, data, view, digits } = shown;
  const { clock, offset } = shown.clock;
  const scheme = useColorScheme();
  const [chart, setChart] = useState<TradeChart | null>(null);

  useEffect(() => {
    if (!container.current) return undefined;
    const created = new TradeChart(container.current);
    setChart(created);
    return () => {
      created.destroy();
      setChart(null);
    };
  }, [container]);

  useEffect(() => chart?.setClock({ clock, offset }), [chart, clock, offset]);

  // Los colores se toman al dibujar: con otro tema se dibuja de nuevo, después de esto.
  useEffect(() => chart?.applyTheme(), [chart, scheme]);

  useEffect(() => {
    if (data) chart?.show(`${position}:${data.timeframe}`, data, view, digits);
  }, [chart, scheme, position, data, view, digits]);

  return chart;
}
