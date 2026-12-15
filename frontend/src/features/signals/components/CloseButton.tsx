import { useLive } from "@/shared/live/LiveProvider";
import { isSimulated } from "@/shared/live/state";
import type { TradeActions } from "../hooks/useOrderDesk";
import { closeTitle } from "../lib/signalText";
import { ConfirmButton } from "./ConfirmButton";

/** Cierra ya a mercado una operación abierta, sin esperar a su SL o su TP. */
export function CloseButton({ actions, onClose }: { actions: TradeActions; onClose: () => void }) {
  const simulated = useLive(isSimulated);
  return (
    <ConfirmButton
      label="Cerrar"
      confirmLabel="Confirmar cierre"
      busyLabel="Cerrando…"
      title={closeTitle(simulated)}
      isBusy={actions.isBusy}
      isDisabled={!actions.canSend("close")}
      onConfirm={onClose}
    />
  );
}
