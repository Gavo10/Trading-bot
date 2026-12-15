import { useSyncExternalStore } from "react";

const DARK = "(prefers-color-scheme: dark)";

function subscribe(listener: () => void): () => void {
  const query = window.matchMedia(DARK);
  query.addEventListener("change", listener);
  return () => query.removeEventListener("change", listener);
}

export const useColorScheme = (): "dark" | "light" =>
  useSyncExternalStore(subscribe, () => (window.matchMedia(DARK).matches ? "dark" : "light"));
