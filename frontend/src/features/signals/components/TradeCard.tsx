import { type ReactNode, useId, useState } from "react";
import { SideLabel } from "@/shared/ui/SideLabel";
import type { TradeActions } from "../hooks/useOrderDesk";
import { OrderNotices } from "./OrderNotices";

/** Si la operación está en la gráfica, la cabecera de la tarjeta la elige para verla sola. */
export interface Selection {
  isSelected: boolean;
  isRevealed: boolean;
  onSelect: (id: string) => void;
}

/** Sin valor, la fila no se enseña. */
export type DetailRow = readonly [label: string, value: string | null | false | undefined];

interface Props extends Selection {
  id: string;
  side: "long" | "short";
  source: string;
  figure: ReactNode;
  /** Su aspecto: `pending`, `accepted` o `missed`. */
  status: string;
  isOnChart: boolean;
  odds?: ReactNode;
  buttons: ReactNode;
  closeAt?: ReactNode;
  details: readonly DetailRow[];
  /** Se ve siempre, con o sin detalles. */
  note?: string | null;
  actions: TradeActions;
}

/** Lo común de las tarjetas: lo esencial a la vista y el resto en «Detalles». */
export function TradeCard(props: Props) {
  const { id, status, isOnChart, isSelected, isRevealed } = props;
  const [isExpanded, setExpanded] = useState(false);
  const detailsId = useId();
  const classes = ["signal", status, isOnChart && "selectable", isSelected && "selected", isRevealed && "revealed"];
  return (
    <article className={classes.filter(Boolean).join(" ")} data-id={id}>
      <CardHead {...props} />
      {props.odds}
      <div className="signal-actions">
        <button
          type="button"
          className="details-toggle"
          aria-expanded={isExpanded}
          aria-controls={isExpanded ? detailsId : undefined}
          onClick={() => setExpanded(!isExpanded)}
        >
          Detalles
          <span className="chevron" aria-hidden="true">
            ▾
          </span>
        </button>
        {props.buttons}
      </div>
      {props.closeAt}
      {isExpanded && <CardDetails id={detailsId} rows={props.details} />}
      {props.note && <p className="signal-error">{props.note}</p>}
      <OrderNotices actions={props.actions} />
    </article>
  );
}

function CardHead({ id, side, source, figure, isOnChart, isSelected, onSelect }: Props) {
  const content = (
    <>
      <SideLabel side={side} />
      <span className="strategy">{source}</span>
      {figure}
    </>
  );
  if (!isOnChart) return <div className="signal-head">{content}</div>;
  return (
    <button
      type="button"
      className="signal-head"
      aria-pressed={isSelected}
      title={
        isSelected
          ? "Clic para volver a ver todos los trades en la gráfica"
          : "Clic para ver solo este trade en la gráfica"
      }
      onClick={() => onSelect(id)}
    >
      {content}
    </button>
  );
}

function CardDetails({ id, rows }: { id: string; rows: readonly DetailRow[] }) {
  return (
    <dl className="details" id={id}>
      {rows.map(
        ([label, value]) =>
          value && (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </div>
          ),
      )}
    </dl>
  );
}
