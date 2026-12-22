import { type FocusEvent, useCallback, useRef, useState } from "react";
import { SideLabel } from "@/shared/ui/SideLabel";
import { useAlerts } from "../hooks/useAlerts";
import { useCountdown } from "../hooks/useCountdown";
import { type Alert, alertCardId, alertKey, alertText } from "../lib/alertText";
import "./alerts.css";

const LEAVE_MS = 180;

interface Props {
  /** Va al símbolo del aviso y enseña su tarjeta. */
  onOpen: (symbol: string, cardId: string) => void;
}

/** Posibles trades de otros símbolos: arriba al centro, como mucho tres. */
export function Alerts({ onOpen }: Props) {
  const { alerts, dismiss } = useAlerts();
  return (
    <section className="alerts" aria-label="Avisos de otros símbolos" aria-live="polite">
      {alerts.map((alert) => (
        <Toast
          key={alertKey(alert)}
          alert={alert}
          onDismiss={dismiss}
          onOpen={() => {
            dismiss(alert);
            onOpen(alert.symbol, alertCardId(alert));
          }}
        />
      ))}
    </section>
  );
}

/** Dura lo que la señal en la lista. Con el ratón o el foco encima, se para. */
function Toast({ alert, onDismiss, onOpen }: { alert: Alert; onDismiss: (alert: Alert) => void; onOpen: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const [isLeaving, setLeaving] = useState(false);
  const leave = useCallback(() => {
    setLeaving(true);
    setTimeout(() => onDismiss(alert), LEAVE_MS);
  }, [alert, onDismiss]);
  const { pause, resume } = useCountdown(alert.ttl * 1000, leave);
  const { source, detail, figure } = alertText(alert);

  const onBlur = (event: FocusEvent) => {
    const isInside = event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget);
    if (!isInside && !box.current?.matches(":hover")) resume();
  };
  const onPointerLeave = () => {
    if (!box.current?.matches(":focus-within")) resume();
  };

  return (
    <div
      ref={box}
      className={isLeaving ? "alert leaving" : "alert"}
      onPointerEnter={pause}
      onPointerLeave={onPointerLeave}
      onFocus={pause}
      onBlur={onBlur}
    >
      <button type="button" className="alert-open" title={`Ver en ${alert.symbol}`} onClick={onOpen}>
        <span className="alert-head">
          <SideLabel side={alert.side} />
          <strong className="alert-symbol">{alert.symbol}</strong>
          <span className="alert-source">{source}</span>
          {figure && <strong className="alert-figure">{figure}</strong>}
        </span>
        <span className="alert-detail">{detail}</span>
      </button>
      <button
        type="button"
        className="icon-button alert-close"
        title="Cerrar aviso"
        aria-label="Cerrar aviso"
        onClick={leave}
      >
        ×
      </button>
      <span className="alert-time" style={{ animationDuration: `${alert.ttl}s` }} />
    </div>
  );
}
