import { type RefObject, useEffect, useRef, useState } from "react";
import { type Lesson, delayOf, sceneOf, stepDuration } from "../lib/lesson";
import type { SceneItem } from "../lib/scene";

const prefersReducedMotion = (): boolean => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

interface Playback {
  step: number;
  isPlaying: boolean;
  /** Los elementos que entran salen uno a uno. */
  isAnimated: boolean;
  /** El dibujo se vacía un momento para que todo vuelva a salir. */
  isBlank: boolean;
  seen: ReadonlySet<number>;
  /** Sube con cada paso elegido, aunque sea el mismo: su tiempo vuelve a contar desde cero. */
  turn: number;
}

export interface LessonPlayer extends Playback {
  items: readonly SceneItem[];
  drawing: RefObject<SVGSVGElement | null>;
  last: number;
  /** Lo que dura el paso actual al reproducir, en milisegundos. */
  duration: number;
  isVisible: (item: SceneItem) => boolean;
  delay: (item: SceneItem) => number;
  goTo: (step: number, isAnimated: boolean) => void;
  togglePlay: () => void;
}

/**
 * Los pasos de una lección. Empieza sola, salvo con el movimiento reducido, y se pausa al salir de la sección o de la
 * pestaña del navegador.
 */
export function useLessonPlayer(lesson: Lesson, isActive: boolean): LessonPlayer {
  const [items] = useState(() => sceneOf(lesson));
  const [playback, setPlayback] = useState<Playback>(() => ({
    step: 1,
    isPlaying: !prefersReducedMotion(),
    isAnimated: !prefersReducedMotion(),
    isBlank: true,
    seen: new Set([1]),
    turn: 0,
  }));
  const drawing = useRef<SVGSVGElement>(null);
  const { step, isPlaying, isAnimated, isBlank, turn } = playback;
  const last = lesson.steps.length;
  const duration = stepDuration(lesson, items, step);

  useEffect(() => {
    if (!isBlank) return;
    drawing.current?.getBoundingClientRect(); // el navegador tiene que ver el dibujo vacío antes de la transición
    setPlayback((before) => ({ ...before, isBlank: false }));
  }, [isBlank]);

  useEffect(() => {
    if (!isPlaying) return;
    const timer = setTimeout(() => {
      setPlayback((before) => (before.step < last ? moved(before, before.step + 1, true) : paused(before)));
    }, duration);
    return () => clearTimeout(timer);
  }, [isPlaying, last, duration, turn]);

  useEffect(() => {
    if (!isActive) {
      setPlayback(paused);
      return;
    }
    const pauseIfHidden = () => {
      if (document.hidden) setPlayback(paused);
    };
    document.addEventListener("visibilitychange", pauseIfHidden);
    return () => document.removeEventListener("visibilitychange", pauseIfHidden);
  }, [isActive]);

  return {
    ...playback,
    items,
    drawing,
    last,
    duration,
    isVisible: (item) => !isBlank && item.steps.has(step),
    delay: (item) => (isAnimated && !isBlank ? delayOf(item, lesson, step) : 0),
    goTo: (next, animated) => setPlayback((before) => moved(before, Math.min(last, Math.max(1, next)), animated)),
    togglePlay: () =>
      setPlayback((before) => {
        if (before.isPlaying) return paused(before);
        const isReplay = before.step === last;
        return { ...(isReplay ? { ...moved(before, 1, true), isBlank: true } : before), isPlaying: true };
      }),
  };
}

const paused = (before: Playback): Playback => ({ ...before, isPlaying: false });

const moved = (before: Playback, step: number, isAnimated: boolean): Playback => ({
  ...before,
  step,
  isAnimated: isAnimated && !prefersReducedMotion(),
  seen: new Set([...before.seen, step]),
  turn: before.turn + 1,
});
