import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "./client";

interface Result<T> {
  data: T | null;
  /** Cuándo llegó `data`, en milisegundos. */
  at: number | null;
  /** El fallo de la última petición. `data` sigue siendo la anterior. */
  error: string | null;
}

export interface Polled<T> extends Result<T> {
  isLoading: boolean;
  refresh: () => void;
}

const EMPTY = { data: null, at: null, error: null };

/**
 * Pide los datos al empezar y cada `interval` ms, solo mientras `isActive`. Con otra función `load` se empieza de cero.
 * Una respuesta que llega después que otra más nueva, o después de dejar de pedir, no vale.
 */
export function usePolling<T>(load: () => Promise<T>, isActive: boolean, interval: number): Polled<T> {
  const [result, setResult] = useState<Result<T> & { source: typeof load }>({ ...EMPTY, source: load });
  const [pending, setPending] = useState(0);
  const order = useRef({ lastSent: 0, oldestValid: 0 });

  const refresh = useCallback(async () => {
    const id = ++order.current.lastSent;
    const apply = (change: Partial<Result<T>>) => {
      if (id < order.current.oldestValid) return;
      order.current.oldestValid = id;
      setResult((before) => ({ ...(before.source === load ? before : EMPTY), error: null, ...change, source: load }));
    };
    setPending((count) => count + 1);
    try {
      const data = await load();
      apply({ data, at: Date.now() });
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      apply({ error: error.message });
    } finally {
      setPending((count) => count - 1);
    }
  }, [load]);

  useEffect(() => {
    if (!isActive) return undefined;
    void refresh();
    const requests = order.current;
    const timer = setInterval(() => void refresh(), interval);
    return () => {
      clearInterval(timer);
      requests.oldestValid = requests.lastSent + 1;
    };
  }, [isActive, interval, refresh]);

  const { data, at, error } = result.source === load ? result : EMPTY;
  return { data, at, error, isLoading: pending > 0, refresh: () => void refresh() };
}
