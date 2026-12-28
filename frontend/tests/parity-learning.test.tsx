import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { LearningSection } from "@/features/learning";
import { STORAGE_KEYS, writeText } from "@/shared/lib/storage";
import { shapeText, textOf } from "./references/describe";
import learning from "./references/learning.json";

/** Lo que cambió a propósito: los textos ya no nombran los archivos del programa. */
const REWORDED: readonly (readonly [string, string])[] = [
  [" (signals.py y exits.py)", ""],
  [" (levels.py)", ""],
  [" (backtest.py)", ""],
  [" (backtest.montecarlo)", ""],
  [" (signals.py)", ""],
  [" (trade_odds.py)", ""],
  ["son los que calculan signals.py y trade_odds.py con", "son los que calcula el propio bot con"],
];
/** Lecciones que el original no tenía. */
const NEW_LESSONS = ["ICT", "Estrategias de YouTube"];
const reworded = (text: string) => REWORDED.reduce((changed, [before, after]) => changed.replace(before, after), text);

const find = (selector: string) => document.querySelector(selector);
const all = (selector: string) => [...document.querySelectorAll<HTMLElement>(selector)];

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
});

describe("Aprendizaje como el de la página original", () => {
  it("las mismas lecciones, en el mismo orden y grupo, más las nuevas", () => {
    render(<LearningSection isActive />);
    const menu = all(".lesson-group").flatMap((group) =>
      [...group.querySelectorAll("button")].map((pick) => [textOf(group.querySelector("p")), textOf(pick)]),
    );
    expect(menu.filter(([group]) => !NEW_LESSONS.includes(group ?? ""))).toEqual(
      learning.map(({ group, name }) => [group, name]),
    );
    expect(menu).toContainEqual(["ICT", "ICT"]);
  });

  it.each(learning.map((lesson) => [lesson.name, lesson] as const))("%s", (_, expected) => {
    writeText(STORAGE_KEYS.lesson, expected.id);
    render(<LearningSection isActive />);
    const shapes = all(".lesson-svg > *").map((node) => ({ shape: shapeText(node), steps: {} as Record<string, number> }));
    const steps = all(".lesson-steps button").map((pill, index) => {
      fireEvent.click(pill);
      all(".lesson-svg > *").forEach((node, position) => {
        const item = shapes[position];
        if (item && node.classList.contains("on")) item.steps[index + 1] = Number.parseFloat(node.style.transitionDelay);
      });
      return {
        label: pill.getAttribute("aria-label"),
        title: textOf(find(".lesson-caption h4")),
        text: textOf(find(".lesson-caption p")),
        list: all(".lesson-caption li").map(textOf),
        after: textOf(find(".lesson-after")),
        milliseconds: Number.parseFloat(all(".lesson-progress span")[0]?.style.animationDuration ?? ""),
      };
    });
    const { id, group, name, title, intro, note, shapes: expectedShapes, all: everyStep } = expected;
    expect(textOf(screen.getByRole("heading", { level: 3 }))).toBe(title);
    expect(textOf(find(".learning-intro"))).toBe(reworded(intro));
    expect(textOf(find(".lesson-note"))).toBe(reworded(note));
    expect(steps).toEqual(expected.steps);
    expect(all(".lesson-text ol > li").map(textOf)).toEqual(everyStep);
    const drawn = shapes.map(({ shape, steps: delays }) => `${shape} @ ${JSON.stringify(delays).replace(/"/g, "")}`);
    expect(drawn).toEqual(expectedShapes);
    expect(textOf(find(".lesson-pick[aria-pressed=true]"))).toBe(name);
    expect([id, group]).not.toContain("");
  });
});
