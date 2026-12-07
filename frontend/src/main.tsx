import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { applyTheme } from "./lib/theme";
import "./styles/base.css";
import "./styles/app.css";

applyTheme();
window.matchMedia?.("(prefers-color-scheme: light)").addEventListener("change", () => applyTheme());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
