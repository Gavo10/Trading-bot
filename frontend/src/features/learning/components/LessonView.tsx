import { useId } from "react";
import { useLessonPlayer } from "../hooks/useLessonPlayer";
import type { Lesson } from "../lib/lesson";
import { LessonControls } from "./LessonControls";
import { LessonDrawing } from "./LessonDrawing";

/** Una lección: el dibujo con sus controles, el texto del paso y todos los pasos en texto. */
export function LessonView({ lesson, isActive }: { lesson: Lesson; isActive: boolean }) {
  const player = useLessonPlayer(lesson, isActive);
  const id = useId();
  const info = lesson.steps[player.step - 1];

  return (
    <figure className="lesson">
      <div className="lesson-stage">
        <div className="lesson-head">
          <h3 id={`${id}-name`}>{lesson.title}</h3>
          <p className="learning-intro">{lesson.intro}</p>
        </div>
        <LessonDrawing
          lessonId={lesson.id}
          player={player}
          labelledBy={`${id}-name ${id}-step ${id}-text`}
        />
        <LessonControls steps={lesson.steps} player={player} />
      </div>
      <figcaption className="lesson-caption" aria-live="polite">
        <h4 id={`${id}-step`}>{`${player.step} · ${info?.title}`}</h4>
        <p id={`${id}-text`}>{info?.text}</p>
        {info?.list && <StepList lines={info.list} />}
        {info?.after && <p className="lesson-after">{info.after}</p>}
      </figcaption>
      <div className="lesson-more">
        <details className="lesson-text">
          <summary>Todos los pasos en texto</summary>
          <ol>
            {lesson.steps.map(({ title, text, list, after }) => (
              <li key={title}>
                <b>{title}</b>
                {`. ${text}`}
                {list && <StepList lines={list} />}
                {after}
              </li>
            ))}
          </ol>
        </details>
        <p className="lesson-note">{lesson.note}</p>
      </div>
    </figure>
  );
}

function StepList({ lines }: { lines: readonly string[] }) {
  return (
    <ul>
      {lines.map((line) => (
        <li key={line}>{line}</li>
      ))}
    </ul>
  );
}
