import { type KeyboardEvent, useEffect, useState } from "react";

const CONFIRM_MS = 5000;
const DOUBLE_CLICK_MS = 400;

/**
 * Un botón que pide confirmar: el primer clic lo prepara durante 5 segundos y el segundo llama a `onConfirm`. El segundo
 * tiene que llegar al menos 400 ms después, para que un doble clic no confirme, y dejar pulsada la tecla no cuenta.
 */
export function useConfirm(isDisabled: boolean, onConfirm: () => void) {
  const [armedAt, setArmedAt] = useState<number | null>(null);
  if (isDisabled && armedAt !== null) setArmedAt(null);

  useEffect(() => {
    if (armedAt === null) return undefined;
    const timer = setTimeout(() => setArmedAt(null), CONFIRM_MS);
    return () => clearTimeout(timer);
  }, [armedAt]);

  const onClick = () => {
    const now = Date.now();
    if (armedAt === null) {
      setArmedAt(now);
    } else if (now - armedAt >= DOUBLE_CLICK_MS) {
      setArmedAt(null);
      onConfirm();
    }
  };
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.repeat) event.preventDefault();
  };
  return { isArmed: armedAt !== null, buttonProps: { disabled: isDisabled, onClick, onKeyDown } };
}
