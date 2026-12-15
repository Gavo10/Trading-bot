import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";
import { backendProxy } from "./dev-proxy.ts";

const HOST = "127.0.0.1";
const PORT = Number(process.env.DEV_PORT ?? 5173);
const BACKEND = new URL(process.env.BACKEND_URL ?? "http://127.0.0.1:8010").origin;

export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 700 }, // va en un solo archivo: la sirve este mismo equipo
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    host: HOST,
    port: PORT,
    strictPort: true,
    cors: false,
    proxy: backendProxy(BACKEND, `http://${HOST}:${PORT}`),
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}", "tests/**/*.test.{ts,tsx}"],
    setupFiles: "tests/setup.ts",
    restoreMocks: true,
  },
});
