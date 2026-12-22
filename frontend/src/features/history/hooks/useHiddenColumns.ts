import { useState } from "react";
import { STORAGE_KEYS, writeText } from "@/shared/lib/storage";
import { type ColumnKey, savedHiddenColumns, toggleColumn } from "../lib/columns";

export interface HiddenColumns {
  hidden: ReadonlySet<ColumnKey>;
  toggle: (key: ColumnKey) => void;
  showAll: () => void;
}

/** Las columnas que el usuario ha quitado, que se recuerdan. */
export function useHiddenColumns(): HiddenColumns {
  const [hidden, setHidden] = useState(savedHiddenColumns);
  const save = (next: ReadonlySet<ColumnKey>) => {
    writeText(STORAGE_KEYS.historyColumns, JSON.stringify([...next]));
    setHidden(next);
  };
  return { hidden, toggle: (key) => save(toggleColumn(hidden, key)), showAll: () => save(new Set()) };
}
