import type { CandlestickData, UTCTimestamp } from "lightweight-charts";
import type { Candle } from "@/shared/api/contract";

/** La librería distingue las horas en segundos con un tipo propio; el dato es el mismo. */
export const toSeriesBar = (bar: Candle): CandlestickData<UTCTimestamp> => ({ ...bar, time: bar.time as UTCTimestamp });
export const toSeriesData = (bars: readonly Candle[]): CandlestickData<UTCTimestamp>[] => bars.map(toSeriesBar);
