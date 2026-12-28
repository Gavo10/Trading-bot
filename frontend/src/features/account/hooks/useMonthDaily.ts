import { useCallback, useEffect, useState } from "react";
import { ApiError, request } from "@/shared/api/client";
import { useLive } from "@/shared/live/LiveProvider";
import type { DailyResponse } from "@/shared/api/contract";
import type { Month } from "../lib/month";

const CURRENT_EVERY_MS = 60_000;  // el mes en curso se vuelve a leer cada minuto

/** Cambia cuando se cierra una operación: el servidor manda el resultado de la semana al momento. */
const closedSoFar = (days: readonly { profit: number; trades: number }[] | undefined): string =>
  (days ?? []).map((day) => `${day.trades}:${day.profit}`).join(",");

/** El resultado de cada día de `month`. `isCurrent`: es el mes en curso, que sigue cambiando y se vuelve a leer al
 * cerrarse una operación. */
export function useMonthDaily(month: Month, isCurrent: boolean) {
  const closed = useLive((state) =>
    [state.daily?.all.days, state.daily?.operated.days].map(closedSoFar).join("|"),
  );
  const [data, setData] = useState<{ key: string; daily: DailyResponse } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setLoading] = useState(false);
  const key = `${month.year}-${month.month}`;

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const daily = await request("GET /api/daily/month", { path: {}, query: { year: month.year, month: month.month } });
      setData({ key, daily });
      setError(null);
    } catch (failure) {
      if (!(failure instanceof ApiError)) throw failure;
      setError(`No se pudo leer el mes: ${failure.message}`);
    } finally {
      setLoading(false);
    }
  }, [key, month.year, month.month]);

  // Mes en curso: al cambiar el de la semana (`closed`) y, por si acaso, cada minuto
  const watched = isCurrent ? closed : "";
  useEffect(() => {
    void load();
    if (!isCurrent) return;
    const timer = window.setInterval(() => void load(), CURRENT_EVERY_MS);
    return () => window.clearInterval(timer);
  }, [load, isCurrent, watched]);

  return { daily: data?.key === key ? data.daily : null, error, isLoading, reload: () => void load() };
}
