import { type ReactNode, createElement } from "react";
import type { LessonPlayer } from "../hooks/useLessonPlayer";
import { HEIGHT, type SceneItem, type Shape, WIDTH } from "../lib/scene";

interface LessonDrawingProps {
  /** De ella depende, en el celular, el tamaño de los textos. */
  lessonId: string;
  player: LessonPlayer;
  labelledBy: string;
}

export function LessonDrawing({ lessonId, player, labelledBy }: LessonDrawingProps) {
  const { items, drawing, isBlank, isVisible, delay } = player;
  const stateOf = (item: SceneItem) => ({
    className: [item.attributes.className, "lx", isVisible(item) && "on"].filter(Boolean).join(" "),
    style: { transitionDelay: `${delay(item)}ms` },
  });
  const frame = {
    ref: drawing,
    className: isBlank ? "lesson-svg instant" : "lesson-svg",
    "data-lesson": lessonId,
    viewBox: `0 0 ${WIDTH} ${HEIGHT}`,
    role: "img",
    "aria-labelledby": labelledBy,
  };
  return createElement("svg", frame, ...items.map((item) => drawn(item, stateOf(item))));
}

/** El dibujo es fijo y no cambia de orden: sus elementos van sin clave. */
const drawn = ({ tag, attributes, text, children = [] }: Shape, state?: object): ReactNode =>
  createElement(tag, { ...attributes, ...state }, text, ...children.map((child) => drawn(child)));
