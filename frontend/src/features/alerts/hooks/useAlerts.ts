import { useCallback, useEffect, useRef, useState } from "react";
import { useConnection } from "@/shared/live/LiveProvider";
import { type Alert, alertKey } from "../lib/alertText";

const MAX_ALERTS = 3;

/** Los avisos a la vista, el más nuevo primero. Ninguno sale dos veces ni es del símbolo que se está mirando. */
export function useAlerts() {
  const connection = useConnection();
  const [alerts, setAlerts] = useState<readonly Alert[]>([]);
  const seen = useRef(new Set<string>());

  useEffect(
    () =>
      connection.onMessage((message) => {
        if (message.type === "history") {
          setAlerts((shown) => shown.filter((alert) => alert.symbol !== message.symbol_key)); // ya se ven en la lista
        }
        if (message.type !== "update") return;
        const current = connection.store.get().symbolKey;
        const fresh = (message.alerts ?? []).filter(
          (alert) => alert.symbol !== current && !seen.current.has(alertKey(alert)),
        );
        if (!fresh.length) return;
        for (const alert of fresh) seen.current.add(alertKey(alert));
        setAlerts((shown) => [...fresh.toReversed(), ...shown].slice(0, MAX_ALERTS));
      }),
    [connection],
  );

  const dismiss = useCallback((alert: Alert) => setAlerts((shown) => shown.filter((other) => other !== alert)), []);
  return { alerts, dismiss };
}
