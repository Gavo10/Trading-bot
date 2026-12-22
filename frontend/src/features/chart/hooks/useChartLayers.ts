import { useEffect, useMemo } from "react";
import type { ChartLevels } from "@/shared/api/contract";
import { useLive } from "@/shared/live/LiveProvider";
import { timeframeSeconds } from "@/shared/trading/timeframes";
import { chartTrades, visibleTelegram } from "@/shared/trading/trades";
import { useColorScheme } from "@/shared/chart/useColorScheme";
import type { PriceChart } from "../engine/PriceChart";
import { watchedIn } from "../lib/watch";
import type { LayerToggles } from "./useLayerToggles";

const NO_LEVELS: ChartLevels = { sr: [], fib: null };

/** Mantiene las capas de la gráfica al día. `selected`: la única operación que se dibuja; null, todas. */
export function useChartLayers(chart: PriceChart | null, toggles: LayerToggles, selected: string | null): void {
  const scheme = useColorScheme();
  const timeframe = useLive((state) => state.timeframe);
  const zones = useLive((state) => state.zones);
  const watch = useLive((state) => state.watch);
  const levels = useLive((state) => state.levels?.timeframes[state.timeframe] ?? NO_LEVELS);
  const isPatternsOff = useLive((state) => state.patternsAgent?.enabled === false);
  const signals = useLive((state) => state.signals);
  const positions = useLive((state) => state.positions);
  const telegram = useLive(visibleTelegram);
  const { zoneKinds, levelKinds, isWatchShown } = toggles;

  const trades = useMemo(
    () => chartTrades({ signals, positions, telegram }, timeframeSeconds(timeframe)),
    [signals, positions, telegram, timeframe],
  );
  // Si la elegida ya se cerró, se vuelven a ver todas.
  const shownTrade = trades.some((trade) => trade.id === selected) ? selected : null;

  // Los colores de cada capa se toman al ponerla: con otro tema se ponen todas de nuevo, después de esto.
  useEffect(() => chart?.applyTheme(), [chart, scheme]);

  useEffect(() => {
    chart?.setZones((zones?.zones ?? []).filter((zone) => zoneKinds.has(zone.kind)));
  }, [chart, zones, zoneKinds]);

  useEffect(() => {
    const items = isWatchShown && !isPatternsOff ? watchedIn(watch?.items ?? [], timeframe) : [];
    chart?.setWatched(items.filter((item) => item.wait));
  }, [chart, scheme, watch, timeframe, isWatchShown, isPatternsOff]);

  useEffect(() => {
    chart?.setLevels({
      sr: levelKinds.has("sr") ? levels.sr : [],
      fib: levelKinds.has("fib") ? levels.fib : null,
    });
  }, [chart, scheme, levels, levelKinds]);

  useEffect(() => {
    chart?.setTrades(shownTrade === null ? trades : trades.filter((trade) => trade.id === shownTrade));
  }, [chart, scheme, trades, shownTrade]);

  useEffect(() => {
    if (shownTrade !== null) chart?.revealTrade(shownTrade);
  }, [chart, shownTrade]);
}
