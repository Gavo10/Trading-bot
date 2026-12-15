import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  if (typeof document === "undefined") return; // las pruebas del proxy no tienen página
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
});
