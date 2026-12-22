import { useState } from "react";
import { STORAGE_KEYS, readText, writeText } from "@/shared/lib/storage";
import { LESSONS } from "../lessons";
import type { Lesson } from "../lib/lesson";
import { at } from "../lib/scene";
import { LessonMenu } from "./LessonMenu";
import { LessonView } from "./LessonView";
import "./learning.css";

const savedLesson = (): Lesson => {
  const saved = readText(STORAGE_KEYS.lesson);
  return LESSONS.find(({ id }) => id === saved) ?? at(LESSONS, 0);
};

/** «Aprendizaje»: cómo trabajan los agentes, paso a paso. */
export function LearningSection({ isActive }: { isActive: boolean }) {
  const [lesson, setLesson] = useState(savedLesson);
  const choose = (next: Lesson) => {
    writeText(STORAGE_KEYS.lesson, next.id);
    setLesson(next);
  };

  return (
    <section className="learning-view" aria-labelledby="learning-title" hidden={!isActive}>
      <div className="card learning-card">
        <div className="card-head">
          <h2 id="learning-title">Aprendizaje · cómo trabajan los agentes</h2>
        </div>
        <div className="learning-layout">
          <LessonMenu lessons={LESSONS} chosen={lesson.id} onChoose={choose} />
          <LessonView key={lesson.id} lesson={lesson} isActive={isActive} />
        </div>
      </div>
    </section>
  );
}
