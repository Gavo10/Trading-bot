import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Los números se escriben igual en todos los equipos, también los de las referencias.
Intl.NumberFormat = class extends Intl.NumberFormat {
  constructor(locale: Intl.LocalesArgument = "en-US", options?: Intl.NumberFormatOptions) {
    super(locale, options);
  }
} as typeof Intl.NumberFormat;

afterEach(() => {
  if (typeof document === "undefined") return; // las pruebas del proxy no tienen página
  cleanup();
  localStorage.clear();
  sessionStorage.clear();
});
