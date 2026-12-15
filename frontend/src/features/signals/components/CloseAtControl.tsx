import { useLive } from "@/shared/live/LiveProvider";
import { digitsOf } from "@/shared/live/state";
import type { TradeActions } from "../hooks/useOrderDesk";

const MAX_TARGETS = 3;

interface Props {
  tps: readonly number[];
  closeAt: number | null;
  /** Cuántos TP ha tocado ya: esos no se pueden elegir. */
  reached: number;
  actions: TradeActions;
  onChange: (tp: number | null) => void;
}

/** En qué TP se cierra la operación entera. Pulsando el elegido, vuelve a ser el último. */
export function CloseAtControl({ tps, closeAt, reached, actions, onChange }: Props) {
  const digits = useLive(digitsOf);
  if (tps.length < 2) return null;
  return (
    <div className="close-at">
      <span>Cerrar todo en</span>
      <fieldset className="segmented" aria-label="Cerrar la posición entera al llegar a un TP">
        {tps.slice(0, MAX_TARGETS).map((price, index) => {
          const number = index + 1;
          const isChosen = closeAt === number;
          return (
            <button
              key={number}
              type="button"
              aria-pressed={isChosen}
              disabled={!actions.canSend("close-at") || (!isChosen && number <= reached)}
              title={
                isChosen
                  ? `Desactivar: la posición vuelve a cerrarse en TP${tps.length}`
                  : `Cerrar la posición entera al llegar a TP${number} (${price.toFixed(digits)})`
              }
              onClick={() => onChange(isChosen ? null : number)}
            >
              TP{number}
            </button>
          );
        })}
      </fieldset>
    </div>
  );
}
