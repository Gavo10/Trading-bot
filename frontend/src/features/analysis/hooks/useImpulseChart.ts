import { type RefObject, useEffect, useState } from "react";
import type { FibonacciResponse } from "@/shared/api/contract";
import { useColorScheme } from "@/shared/chart/useColorScheme";
import { ImpulseChart } from "../engine/ImpulseChart";

/** Crea la gráfica del impulso en `container` y la mantiene al día. */
export function useImpulseChart(container: RefObject<HTMLElement | null>, data: FibonacciResponse): void {
  const scheme = useColorScheme();
  const [chart, setChart] = useState<ImpulseChart | null>(null);

  useEffect(() => {
    if (!container.current) return undefined;
    const created = new ImpulseChart(container.current);
    setChart(created);
    return () => {
      created.destroy();
      setChart(null);
    };
  }, [container]);

  useEffect(() => chart?.applyTheme(), [chart, scheme]);
  useEffect(() => chart?.show(data), [chart, data]);
}
