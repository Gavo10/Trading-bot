import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { LiveProvider } from "@/shared/live/LiveProvider";
import { LiveConnection } from "@/shared/live/connection";
import { App } from "./app/App";

const root = document.getElementById("root");
if (!root) throw new Error("Falta #root en index.html");

createRoot(root).render(
  <StrictMode>
    <LiveProvider connection={new LiveConnection()}>
      <App />
    </LiveProvider>
  </StrictMode>,
);
