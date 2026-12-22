import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { App } from "./App";
import { Obra } from "./Obra";
import "./styles.css";
import "./moon-poster.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {getCurrentWindow().label === "construir" ? <Obra /> : <App />}
  </StrictMode>,
);
