import { useState } from "react";
import { STORAGE_KEYS, readChoices, readText, writeText } from "@/shared/lib/storage";

export const ZONE_KINDS = ["ob", "fvg"] as const;
export const LEVEL_KINDS = ["sr", "fib"] as const;
export type ZoneKind = (typeof ZONE_KINDS)[number];
export type LevelKind = (typeof LEVEL_KINDS)[number];

function useChoices<T extends string>(key: string, valid: readonly T[], fallback: readonly T[]) {
  const [shown, setShown] = useState(() => readChoices(key, valid, fallback));
  const toggle = (choice: T) => {
    const next = new Set(shown);
    if (!next.delete(choice)) next.add(choice);
    writeText(key, JSON.stringify([...next]));
    setShown(next);
  };
  return [shown, toggle] as const;
}

/** Qué capas se ven; el navegador lo recuerda. Los soportes y Fibonacci empiezan apagados. */
export function useLayerToggles() {
  const [zoneKinds, toggleZoneKind] = useChoices(STORAGE_KEYS.zoneKinds, ZONE_KINDS, ZONE_KINDS);
  const [levelKinds, toggleLevelKind] = useChoices(STORAGE_KEYS.levels, LEVEL_KINDS, []);
  const [isWatchShown, setWatchShown] = useState(() => readText(STORAGE_KEYS.watch) !== "0");
  const toggleWatch = () => {
    writeText(STORAGE_KEYS.watch, isWatchShown ? "0" : "1");
    setWatchShown(!isWatchShown);
  };
  return { zoneKinds, toggleZoneKind, levelKinds, toggleLevelKind, isWatchShown, toggleWatch };
}

export type LayerToggles = ReturnType<typeof useLayerToggles>;
