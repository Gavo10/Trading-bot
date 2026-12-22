import { STORAGE_KEYS, readText } from "@/shared/lib/storage";

export const SECTIONS = [
  { key: "panel", label: "Panel" },
  { key: "history", label: "Historial" },
  { key: "analysis", label: "Análisis" },
  { key: "learning", label: "Aprendizaje" },
] as const;

export type SectionKey = (typeof SECTIONS)[number]["key"];

/** La sección en la que se estaba la última vez. */
export function savedSection(): SectionKey {
  const saved = readText(STORAGE_KEYS.view);
  return SECTIONS.find(({ key }) => key === saved)?.key ?? "panel";
}
