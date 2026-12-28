import { useLive } from "@/shared/live/LiveProvider";
import { digitsOf } from "@/shared/live/state";
import { useManualOrder } from "../hooks/useManualOrder";
import "./manual-order.css";

/** Abre a mercado una operación del símbolo que se mira, con el lotaje de «Capital», su SL y su TP. Pide confirmar. */
export function ManualOrderCard() {
  const order = useManualOrder();
  const digits = useLive(digitsOf);
  const { draft, problem } = order;
  const isLong = draft.side === "long";
  // Sin avisos en la caja: el motivo de un botón apagado o de un fallo queda al pasar el ratón por el botón
  const reason = order.result?.text ?? problem ?? undefined;

  return (
    <section className="card manual-order" aria-labelledby="manual-title">
      <div className="card-head">
        <h2 id="manual-title">Abrir operación</h2>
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
              <button type="submit" className="manual-send confirm" title={reason} disabled={!order.canSend}>
                {order.isSending ? "Enviando…" : "Confirmar"}
              </button>
              <button type="button" className="manual-cancel" disabled={order.isSending} onClick={order.cancel}>
                Cancelar
              </button>
            </>
          ) : (
            <button type="submit" className={`manual-send ${isLong ? "buy" : "sell"}`} title={reason} disabled={!order.canSend || problem !== null}>
              {isLong ? "Abrir compra" : "Abrir venta"}
            </button>
          )}
        </div>
      </form>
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
      <input type="number" inputMode="decimal" min={0} step={10 ** -digits} placeholder="Auto" value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)} />
    </label>
  );
}
