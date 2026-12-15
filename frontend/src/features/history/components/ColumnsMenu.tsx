import { useRef, useState } from "react";
import { plural } from "@/shared/lib/format";
import { useDismiss } from "@/shared/ui/useDismiss";
import type { HiddenColumns } from "../hooks/useHiddenColumns";
import { COLUMNS, isLastShown } from "../lib/columns";

/** «Columnas ▾»: qué columnas se ven. */
export function ColumnsMenu({ columns: { hidden, toggle, showAll } }: { columns: HiddenColumns }) {
  const [isOpen, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  useDismiss(isOpen, () => setOpen(false), box, button);

  return (
    <div className="columns-menu" ref={box}>
      <button
        ref={button}
        type="button"
        className="menu-button"
        aria-expanded={isOpen}
        onClick={() => setOpen(!isOpen)}
      >
        Columnas{hidden.size > 0 && <span className="columns-count"> · {plural(hidden.size, "oculta")}</span>}
      </button>
      {isOpen && (
        <div className="menu-pop columns-pop">
          <fieldset aria-label="Columnas que se ven en el historial">
            {COLUMNS.map(({ key, label }) => {
              const isLast = isLastShown(key, hidden);
              return (
                <label key={key} title={isLast ? "Debe verse al menos una columna" : undefined}>
                  <input type="checkbox" checked={!hidden.has(key)} disabled={isLast} onChange={() => toggle(key)} />
                  {label}
                  {key === "symbol" && <small>solo con varios instrumentos</small>}
                </label>
              );
            })}
          </fieldset>
          <button type="button" className="link-button" disabled={!hidden.size} onClick={showAll}>
            Mostrar todas
          </button>
        </div>
      )}
    </div>
  );
}
