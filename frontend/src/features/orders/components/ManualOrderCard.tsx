import { useLive } from "@/shared/live/LiveProvider";
import { digitsOf, isRealAccount } from "@/shared/live/state";
import { useManualOrder } from "../hooks/useManualOrder";
import { draftSummary } from "../lib/manualOrder";
import "./manual-order.css";

/** Abre a mercado una operación del símbolo que se mira, con el lotaje de «Capital», su SL y su TP. Pide confirmar. */
export function ManualOrderCard() {
  const order = useManualOrder();
  const digits = useLive(digitsOf);
  const isReal = useLive(isRealAccount);
  const { draft, problem } = order;
  const isLong = draft.side === "long";
  const summary = `${draftSummary(draft, order.symbol ?? "")}${isReal ? " · cuenta REAL" : ""}`;
  const typed = draft.sl !== "" && draft.tp !== "";
  const hint = order.result?.text ?? (order.isConfirming ? summary : ((typed && problem) || `A mercado con ${draft.lot || "—"} lotes`));
  const isWarning = order.result?.kind === "error" || (order.isConfirming && isReal);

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
          <button type="button" className="buy" aria-pressed={isLong} onClick={() => order.edit({ side: "long" })}>
            Compra
          </button>
          <button type="button" className="sell" aria-pressed={!isLong} onClick={() => order.edit({ side: "short" })}>
            Venta
          </button>
        </fieldset>
        <div className="manual-fields">
          <PriceField label="SL" value={draft.sl} digits={digits} disabled={order.isSending} onChange={(sl) => order.edit({ sl })} />
          <PriceField label="TP" value={draft.tp} digits={digits} disabled={order.isSending} onChange={(tp) => order.edit({ tp })} />
        </div>
        <div className="manual-actions">
          {order.isConfirming ? (
            <>
              <button type="submit" className="manual-send confirm" disabled={!order.canSend}>
                {order.isSending ? "Enviando…" : "Confirmar"}
              </button>
              <button type="button" className="manual-cancel" disabled={order.isSending} onClick={order.cancel}>
                Cancelar
              </button>
            </>
          ) : (
            <button type="submit" className={`manual-send ${isLong ? "buy" : "sell"}`} disabled={!order.canSend || problem !== null}>
              {isLong ? "Abrir compra" : "Abrir venta"}
            </button>
          )}
        </div>
      </form>
      <p className={isWarning ? "manual-hint warn" : "manual-hint"} role="status">
        {hint}
      </p>
    </section>
  );
}

interface FieldProps {
  label: string;
  value: string;
  digits: number;
  disabled: boolean;
  onChange: (value: string) => void;
}

function PriceField({ label, value, digits, disabled, onChange }: FieldProps) {
  return (
    <label className="manual-field">
      <span>{label}</span>
      <input type="number" inputMode="decimal" min={0} step={10 ** -digits} placeholder="Precio" value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}
