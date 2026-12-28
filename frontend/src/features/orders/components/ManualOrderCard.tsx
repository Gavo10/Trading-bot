import { useLive } from "@/shared/live/LiveProvider";
import { digitsOf, isRealAccount } from "@/shared/live/state";
import { useManualOrder } from "../hooks/useManualOrder";
import { draftSummary } from "../lib/manualOrder";
import "./manual-order.css";

/** Abre a mercado una operación del símbolo que se mira, con su lotaje, SL y TP. Pide confirmar antes de enviarla. */
export function ManualOrderCard() {
  const order = useManualOrder();
  const digits = useLive(digitsOf);
  const isReal = useLive(isRealAccount);
  const { draft, problem } = order;
  const step = 10 ** -digits;
  const hint = order.result?.text ?? (order.isConfirming ? `${draftSummary(draft, order.symbol ?? "")}${isReal ? " · cuenta REAL" : ""}` : problem);

  return (
    <section className="card manual-order" aria-labelledby="manual-title">
      <div className="card-head">
        <h2 id="manual-title">Abrir operación</h2>
        <span className="manual-price">{order.price !== null && `${order.symbol} ${order.price.toFixed(digits)}`}</span>
      </div>
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (order.isConfirming) order.send();
          else if (!problem) order.ask();
        }}
      >
        <fieldset className="segmented manual-side" aria-label="Compra o venta" disabled={order.isSending}>
          <button type="button" className="buy" aria-pressed={draft.side === "long"} onClick={() => order.edit({ side: "long" })}>
            Compra
          </button>
          <button type="button" className="sell" aria-pressed={draft.side === "short"} onClick={() => order.edit({ side: "short" })}>
            Venta
          </button>
        </fieldset>
        <div className="manual-fields">
          <NumberField label="Lotaje" value={draft.lot} step={0.01} onChange={(lot) => order.edit({ lot })} disabled={order.isSending} />
          <NumberField label="SL" value={draft.sl} step={step} onChange={(sl) => order.edit({ sl })} disabled={order.isSending} />
          <NumberField label="TP" value={draft.tp} step={step} onChange={(tp) => order.edit({ tp })} disabled={order.isSending} />
        </div>
        <div className="manual-actions">
          {order.isConfirming ? (
            <>
              <button type="submit" className="lot-save" disabled={!order.canSend}>
                {order.isSending ? "Enviando…" : "Confirmar"}
              </button>
              <button type="button" className="manual-cancel" disabled={order.isSending} onClick={order.cancel}>
                Cancelar
              </button>
            </>
          ) : (
            <button type="submit" className={`lot-save ${draft.side === "long" ? "buy" : "sell"}`} disabled={!order.canSend || problem !== null}>
              {draft.side === "long" ? "Abrir compra" : "Abrir venta"}
            </button>
          )}
        </div>
      </form>
      <p className={order.result?.kind === "error" || (order.isConfirming && isReal) ? "kpi-sub warn" : "kpi-sub"} role="status">
        {hint ?? "A mercado, con el SL y el TP en precio."}
      </p>
    </section>
  );
}

interface FieldProps {
  label: string;
  value: string;
  step: number;
  disabled: boolean;
  onChange: (value: string) => void;
}

function NumberField({ label, value, step, disabled, onChange }: FieldProps) {
  return (
    <label className="manual-field">
      <span className="kpi-label">{label}</span>
      <input className="lot-input" type="number" inputMode="decimal" min={0} step={step} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}
