import type { LessonPlayer } from "../hooks/useLessonPlayer";
import type { LessonStep } from "../lib/lesson";

/** Anterior, pausar, siguiente, los pasos y lo que queda del actual. */
export function LessonControls({ steps, player }: { steps: readonly LessonStep[]; player: LessonPlayer }) {
  const { step, last, isPlaying, seen, duration, turn, goTo, togglePlay } = player;
  return (
    <>
      <div className="lesson-controls">
        <button type="button" className="lesson-button" disabled={step === 1} onClick={() => goTo(step - 1, false)}>
          ◀ Anterior
        </button>
        <button type="button" className="lesson-button" aria-pressed={isPlaying} onClick={togglePlay}>
          {isPlaying ? "⏸ Pausar" : step === last ? "↺ Repetir" : "▶ Reproducir"}
        </button>
        <button type="button" className="lesson-button" disabled={step === last} onClick={() => goTo(step + 1, true)}>
          Siguiente ▶
        </button>
        <div className="lesson-steps" role="group" aria-label="Ir al paso">
          {steps.map(({ title }, index) => {
            const number = index + 1;
            return (
              <button
                key={title}
                type="button"
                className={seen.has(number) ? "seen" : undefined}
                aria-label={`Paso ${number}: ${title}`}
                aria-current={number === step ? "step" : undefined}
                title={title}
                onClick={() => goTo(number, number > step)}
              >
                {number}
              </button>
            );
          })}
        </div>
      </div>
      <div className="lesson-progress" aria-hidden="true">
        {isPlaying && <span key={turn} style={{ animationDuration: `${duration}ms` }} />}
      </div>
    </>
  );
}
