import { useEffect, useRef, useState } from "react";

/** Llama a `onEnd` cuando pasan `ms` sin contar las pausas. */
export function useCountdown(ms: number, onEnd: () => void): { pause: () => void; resume: () => void } {
  const [isPaused, setPaused] = useState(false);
  const left = useRef(ms);

  useEffect(() => {
    if (isPaused) return undefined;
    const started = Date.now();
    const timer = setTimeout(onEnd, left.current);
    return () => {
      clearTimeout(timer);
      left.current -= Date.now() - started;
    };
  }, [isPaused, onEnd]);

  return { pause: () => setPaused(true), resume: () => setPaused(false) };
}
