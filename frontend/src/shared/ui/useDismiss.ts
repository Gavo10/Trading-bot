import { type RefObject, useEffect, useEffectEvent } from "react";

type ElementRef = RefObject<HTMLElement | null>;

/** Cierra un menú al pulsar fuera de `box` o con Esc, que devuelve el foco a `button`. */
export function useDismiss(isOpen: boolean, onDismiss: () => void, box: ElementRef, button: ElementRef): void {
  const dismiss = useEffectEvent(onDismiss);

  useEffect(() => {
    if (!isOpen) return undefined;
    const onClick = (event: MouseEvent) => {
      if (event.target instanceof Node && !box.current?.contains(event.target)) dismiss();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      dismiss();
      button.current?.focus();
    };
    document.addEventListener("click", onClick);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("click", onClick);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [isOpen, box, button]);
}
