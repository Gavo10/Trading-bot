// Cómo se leen las dos páginas, la original y esta: lo que se guarda en las referencias es lo que devuelven.

export const textOf = (element: Element | null | undefined): string =>
  (element?.textContent ?? "").replace(/[ \n]+/g, " ").trim();

const STATE_CLASSES = new Set(["lx", "on"]);

/** Un elemento de SVG en una línea, con los números a dos decimales y sin su estado: `line.wick x1=3 x2=3`. */
export function shapeText(element: Element): string {
  const { children, classList } = element;
  const classes = [...classList].filter((name) => !STATE_CLASSES.has(name)).map((name) => `.${name}`);
  const attributes = [...element.attributes]
    .filter(({ name }) => name !== "class" && name !== "style")
    .map(({ name, value }) => `${name}=${value.replace(/-?\d+\.\d+/g, (number) => String(Number(Number(number).toFixed(2))))}`)
    .toSorted();
  const inside = children.length ? `[${[...children].map(shapeText).join("; ")}]` : textOf(element);
  return [element.tagName + classes.join(""), ...attributes, inside].filter(Boolean).join(" ");
}

/** Las filas de una tabla: el texto de cada celda que se ve y, tras «|», su ayuda. */
export const tableRows = (body: Element | null | undefined): string[][] =>
  [...(body?.querySelectorAll("tr") ?? [])].map((row) =>
    [...row.querySelectorAll("td")].map((cell) => [textOf(cell), cell.title].filter(Boolean).join(" | ")),
  );

/** Las opciones de un desplegable y la elegida. */
export const optionsOf = (select: HTMLSelectElement | null | undefined): { options: string[]; value: string } | null =>
  select ? { options: [...select.options].map((option) => `${option.value}=${option.text}`), value: select.value } : null;
