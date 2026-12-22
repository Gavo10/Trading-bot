import { useEffect, useRef, useState } from "react";
import type { HistoryItem, TradeBarsResponse } from "@/shared/api/contract";
import { ApiError, request } from "@/shared/api/client";

const CACHE_SIZE = 50;

interface Bars {
  data: TradeBarsResponse | null;
  error: string | null;
}

/**
 * Las velas de una operación. `timeframe`: la elegida a mano; null, la que decida el servidor. Las de una cerrada no
 * cambian y se guardan; las de una abierta se vuelven a pedir cada vez que cambia `updatedAt`. Al cambiar de temporalidad
 * se siguen viendo las anteriores hasta que llegan las nuevas. Solo vale la respuesta de la última petición.
 */
export function useTradeBars(row: HistoryItem | null, timeframe: string | null, updatedAt: number | null): Bars {
  const [bars, setBars] = useState<Bars & { position: number | null }>({ position: null, data: null, error: null });
  const cache = useRef(new Map<string, TradeBarsResponse>());

  const position = row?.position ?? null;
  const symbol = row?.symbol ?? "";
  const start = row?.open_time ?? 0;
  const end = row?.close_time ?? null;
  const refreshedAt = end === null ? updatedAt : null;

  useEffect(() => {
    if (position === null) return undefined;
    let isCurrent = true;
    const key = `${position}:${timeframe ?? "auto"}`;
    const show = (data: TradeBarsResponse) => setBars({ position, data, error: null });

    const load = async () => {
      const saved = end === null ? undefined : cache.current.get(key);
      if (saved) return show(saved);
      try {
        const data = await request("GET /api/trade-bars", { path: {}, query: { symbol, start, end, timeframe } });
        if (end !== null) remember(cache.current, key, data);
        if (isCurrent) show(data);
      } catch (error) {
        if (!(error instanceof ApiError)) throw error;
        const { message } = error;
        if (isCurrent) {
          setBars((before) => ({ position, data: before.position === position ? before.data : null, error: message }));
        }
      }
    };
    void load();
    return () => {
      isCurrent = false;
    };
  }, [position, symbol, start, end, timeframe, refreshedAt]);

  return bars.position === position ? bars : { data: null, error: null };
}

function remember(cache: Map<string, TradeBarsResponse>, key: string, data: TradeBarsResponse): void {
  cache.set(key, data);
  const [oldest] = cache.keys();
  if (cache.size > CACHE_SIZE && oldest !== undefined) cache.delete(oldest);
}
