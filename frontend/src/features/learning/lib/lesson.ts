import { Scene, type SceneItem } from "./scene";

export interface LessonStep {
  title: string;
  text: string;
  list?: readonly string[];
  after?: string;
}

export interface Lesson {
  id: string;
  group: string;
  /** En el menú. */
  name: string;
  title: string;
  intro: string;
  note: string;
  steps: readonly LessonStep[];
  /** Los milisegundos entre un elemento y el siguiente al aparecer, en los pasos que no llevan la pausa normal. */
  stagger: Readonly<Record<number, number>>;
  draw: (scene: Scene) => void;
}

const DEFAULT_STAGGER_MS = 250;
const MIN_READING_MS = 7000;
const READING_MS_PER_LETTER = 50;

export function sceneOf(lesson: Lesson): readonly SceneItem[] {
  const scene = new Scene(lesson.steps.length);
  lesson.draw(scene);
  return scene.items;
}

/** Cuánto espera un elemento para salir en un paso; cero si ya se veía en el anterior. */
export function delayOf(item: SceneItem, lesson: Lesson, step: number): number {
  const isEntering = item.steps.has(step) && !item.steps.has(step - 1);
  return isEntering ? item.order * (lesson.stagger[step] ?? DEFAULT_STAGGER_MS) : 0;
}

/** Lo que dura un paso al reproducir: lo que tardan en salir sus elementos y el tiempo de leer su texto. */
export function stepDuration(lesson: Lesson, items: readonly SceneItem[], step: number): number {
  const info = lesson.steps[step - 1];
  const letters = info ? [info.text, ...(info.list ?? []), info.after ?? ""].join(" ").length : 0;
  const drawing = Math.max(0, ...items.map((item) => delayOf(item, lesson, step)));
  return drawing + Math.max(MIN_READING_MS, letters * READING_MS_PER_LETTER);
}
