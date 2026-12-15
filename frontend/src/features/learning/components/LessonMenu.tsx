import type { Lesson } from "../lib/lesson";

interface LessonMenuProps {
  lessons: readonly Lesson[];
  chosen: string;
  onChoose: (lesson: Lesson) => void;
}

/** Las lecciones, agrupadas por agente. */
export function LessonMenu({ lessons, chosen, onChoose }: LessonMenuProps) {
  const groups = [...new Set(lessons.map(({ group }) => group))];
  return (
    <nav className="lesson-menu" aria-label="Lecciones">
      {groups.map((group) => (
        <div key={group} className="lesson-group" role="group" aria-label={group}>
          <p className="lesson-group-name">{group}</p>
          {lessons
            .filter((lesson) => lesson.group === group)
            .map((lesson) => (
              <button
                key={lesson.id}
                type="button"
                className="lesson-pick"
                aria-pressed={lesson.id === chosen}
                onClick={() => onChoose(lesson)}
              >
                {lesson.name}
              </button>
            ))}
        </div>
      ))}
    </nav>
  );
}
