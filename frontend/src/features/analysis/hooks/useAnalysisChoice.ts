import { useState } from "react";
import { STORAGE_KEYS, writeText } from "@/shared/lib/storage";
import { type AnalysisChoice, changeChoice, savedChoice } from "../lib/choice";

/** Lo elegido en «Análisis», que se recuerda. */
export function useAnalysisChoice(): [AnalysisChoice, (change: Partial<AnalysisChoice>) => void] {
  const [choice, setChoice] = useState(savedChoice);
  const change = (next: Partial<AnalysisChoice>) => {
    const changed = changeChoice(choice, next);
    writeText(STORAGE_KEYS.analysis, JSON.stringify(changed));
    setChoice(changed);
  };
  return [choice, change];
}
