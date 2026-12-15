import { type RefObject, useEffect, useState } from "react";

const FLASH_MS = 2500;
const SEARCH_MS = 10_000;

/** La señal a la que lleva un aviso. Un objeto nuevo cada vez, aunque sea la misma señal. */
export interface RevealTarget {
  id: string;
  at: number;
}

/**
 * Lleva a la vista la tarjeta de `target` y devuelve su id mientras se marca. Puede tardar en llegar, porque a veces se
 * acaba de cambiar de símbolo: `content` es lo que cambia cuando llegan tarjetas.
 */
export function useReveal(
  list: RefObject<HTMLElement | null>,
  target: RevealTarget | null,
  content: unknown,
): string | null {
  const [found, setFound] = useState<RevealTarget | null>(null);
  const [finished, setFinished] = useState<RevealTarget | null>(null);

  useEffect(() => {
    if (!target || found === target || Date.now() - target.at > SEARCH_MS) return;
    const card = list.current?.querySelector(`[data-id="${CSS.escape(target.id)}"]`);
    if (!card) return;
    card.scrollIntoView({ block: "nearest" });
    setFound(target);
  }, [list, target, found, content]);

  useEffect(() => {
    if (!found) return undefined;
    const timer = setTimeout(() => setFinished(found), FLASH_MS);
    return () => clearTimeout(timer);
  }, [found]);

  return found !== null && found === target && found !== finished ? found.id : null;
}
