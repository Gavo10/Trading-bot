import { signClass, signedAmount } from "@/shared/lib/format";
import { type OddsBasis, type OpenOdds, oddsText } from "../lib/signalText";

export function ProfitFigure({ value }: { value: number | null }) {
  const profit = value ?? 0;
  return (
    <strong className={`signal-figure ${signClass(profit)}`} title="Ganancia o pérdida en vivo">
      {signedAmount(profit)}
    </strong>
  );
}

export function StatusFigure({ text, outcome, title }: { text: string; outcome: string; title?: string | undefined }) {
  return (
    <span className="signal-figure signal-status" data-outcome={outcome} title={title}>
      <span className="dot" />
      {text}
    </span>
  );
}

/** Probabilidad de llegar al siguiente TP antes que al SL; se actualiza con el precio. */
export function OddsLine({ odds, basis }: { odds: OpenOdds; basis: OddsBasis }) {
  const text = oddsText(odds, basis);
  if (!text) return null;
  const { change } = text;
  return (
    <p className="signal-odds" title={text.title}>
      Prob. de {text.target} <strong>{text.value}</strong>
      {text.note}
      {change !== 0 && (
        <span className={`odds-trend ${change > 0 ? "up" : "down"}`}>
          {" "}
          {change > 0 ? "▲" : "▼"} {Math.abs(change)}
        </span>
      )}
    </p>
  );
}
