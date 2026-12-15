import { type RefObject, useEffect, useState } from "react";
import { request } from "@/shared/api/client";
import { useConnection } from "@/shared/live/LiveProvider";
import { PriceChart } from "../engine/PriceChart";

const OLDER_CHUNK = 3000;

/** Crea la gráfica en `container` y le pasa las velas según llegan. `overlays`: lo que hay encima de ella. */
export function usePriceChart(
  container: RefObject<HTMLElement | null>,
  overlays: RefObject<HTMLElement | null>,
): PriceChart | null {
  const connection = useConnection();
  const [chart, setChart] = useState<PriceChart | null>(null);

  useEffect(() => {
    if (!container.current) return undefined;
    const created = new PriceChart(
      container.current,
      () => [...(overlays.current?.children ?? [])],
      (query) => request("GET /api/bars", { path: {}, query: { ...query, count: OLDER_CHUNK } }),
    );
    const unsubscribe = connection.onMessage((message) => {
      if (message.type === "history") created.load(message);
      else if (message.type === "update" && message.bars) created.update(message.bars);
    });
    setChart(created);
    return () => {
      unsubscribe();
      created.destroy();
      setChart(null);
    };
  }, [connection, container, overlays]);

  return chart;
}
