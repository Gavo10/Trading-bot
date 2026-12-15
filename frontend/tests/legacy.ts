import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Funciones y constantes de la interfaz anterior (`backend/legacy_ui/app.js`), tal cual, para comprobar que la nueva
 * dice y calcula lo mismo. Se borra con ella.
 */
const source = readFileSync(resolve(import.meta.dirname, "../../backend/legacy_ui/app.js"), "utf8").replaceAll("\r", "");

/** Las formas en que `app.js` declara algo: de una línea o hasta la llave que lo cierra al principio de una línea. */
const forms = (name: string): string[] => [
  String.raw`^function ${name}\(.*}$`,
  String.raw`^function ${name}\([\s\S]*?^}`,
  String.raw`^const ${name} = .*;.*$`,
  String.raw`^const ${name} = .*{\n[\s\S]*?^}.*;$`,
  String.raw`^const ${name} = [\s\S]*?;`,
];

function declaration(name: string): string {
  for (const form of forms(name)) {
    const found = new RegExp(form, "m").exec(source);
    if (found) return found[0];
  }
  throw new Error(`app.js ya no tiene «${name}»`);
}

type LegacyFunction = (...args: never[]) => unknown;

/** `state`: el estado global que leen esas funciones. Devuelve la última. */
export function legacy<T extends LegacyFunction>(names: readonly string[], state: object = {}, globals: object = {}): T {
  const code = names.map(declaration).join("\n");
  const values = { state, ...globals };
  // oxlint-disable-next-line no-new-func, no-implied-eval -- es código de este mismo repositorio
  const build = new Function(...Object.keys(values), `${code}\nreturn ${names.at(-1)};`);
  return build(...Object.values(values)) as T;
}
