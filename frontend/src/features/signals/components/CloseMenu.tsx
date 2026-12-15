import { useEffect, useRef, useState } from "react";
import { signClass, signedAmount } from "@/shared/lib/format";
import { useLive } from "@/shared/live/LiveProvider";
import type { useCloseGroup } from "../hooks/useCloseGroup";
import { useConfirm } from "../hooks/useConfirm";
import { CLOSE_GROUPS, type CloseGroup, groupTotal } from "../lib/closeGroup";

const GROUPS: readonly CloseGroup[] = ["all", "profit", "loss"];

interface Props {
  symbol: string;
  group: ReturnType<typeof useCloseGroup>;
}

/**
 * «Cerrar ▾»: cierra ya a mercado todas las operaciones del símbolo, las rentables o las no rentables. La confirmación
 * se pierde al cerrar el menú o cambiar de símbolo.
 */
export function CloseMenu({ symbol, group }: Props) {
  const [isOpen, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!isOpen) return undefined;
    const onClick = (event: MouseEvent) => {
      if (event.target instanceof Node && !box.current?.contains(event.target)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("click", onClick);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("click", onClick);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [isOpen]);

  return (
    <div className="close-menu" ref={box}>
      <button
        ref={button}
        type="button"
        className="close-menu-button"
        aria-expanded={isOpen}
        aria-label={`Cerrar operaciones de ${symbol}`}
        title="Cerrar a mercado varias operaciones de este símbolo"
        onClick={() => setOpen(!isOpen)}
      >
        Cerrar
      </button>
      {isOpen && (
        <div className="close-pop">
          <p className="close-pop-title">Cerrar a mercado las de {symbol}</p>
          {GROUPS.map((which) => (
            <GroupButton
              key={which}
              which={which}
              symbol={symbol}
              isDisabled={!group.actions.canSend("close")}
              isClosing={group.closing === which}
              onConfirm={() => void group.close(which).then(() => setOpen(false))}
            />
          ))}
          <p className="close-pop-note">Las de la lista, las abriera quien sea. Rentables: van en positivo.</p>
        </div>
      )}
    </div>
  );
}

interface GroupButtonProps {
  which: CloseGroup;
  symbol: string;
  isDisabled: boolean;
  isClosing: boolean;
  onConfirm: () => void;
}

function GroupButton({ which, symbol, isDisabled, isClosing, onConfirm }: GroupButtonProps) {
  const count = useLive((state) => groupTotal(state, which).count);
  const profit = useLive((state) => groupTotal(state, which).profit);
  const { isArmed, buttonProps } = useConfirm(isDisabled || !count, onConfirm);
  const { name, what } = CLOSE_GROUPS[which];
  const total = count ? `: ${count} (${signedAmount(profit)})` : ": no hay ninguna";
  return (
    <button
      type="button"
      className={isArmed ? "armed" : isClosing ? "busy" : undefined}
      title={`${isArmed ? "Clic otra vez para cerrar ya" : "Cerrar ya a mercado"} ${what} de ${symbol}${total}`}
      {...buttonProps}
    >
      <span>{isClosing ? "Cerrando…" : isArmed ? "Confirmar cierre" : name}</span>
      <span className={`close-figure ${count ? signClass(profit) : ""}`}>
        {count ? `${count} · ${signedAmount(profit)}` : "ninguna"}
      </span>
    </button>
  );
}
