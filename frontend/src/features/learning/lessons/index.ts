import type { Lesson } from "../lib/lesson";
import { fibonacciLessons } from "./fibonacci";
import { ictLesson } from "./ict";
import { monteCarloLesson } from "./monteCarlo";
import { PATTERN_LESSONS } from "./patterns";
import { probabilityLesson } from "./probability";
import { zonesLesson } from "./zones";

/** En el orden del menú. */
export const LESSONS: readonly Lesson[] = [
  ...PATTERN_LESSONS,
  zonesLesson(),
  ictLesson(),
  ...fibonacciLessons(),
  monteCarloLesson(),
  probabilityLesson(),
];
