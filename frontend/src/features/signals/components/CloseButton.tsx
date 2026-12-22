import type { TradeActions } from "../hooks/useOrderDesk";
import { ConfirmButton } from "./ConfirmButton";

/** Cierra ya a mercado una operación abierta, sin esperar a su SL o su TP. */
export function CloseButton({ actions, onClose }: { actions: TradeActions; onClose: () => void }) {
  return (
    <ConfirmButton
      label="Cerrar"
      confirmLabel="Confirmar cierre"
      busyLabel="Cerrando…"
      title="Cierra ahora la posición en MetaTrader al precio de mercado"
      isBusy={actions.isBusy}
      isDisabled={!actions.canSend("close")}
      onConfirm={onClose}
    />
  );
}
