import { getCurrentWindow } from "@tauri-apps/api/window";
import { createRoot } from "react-dom/client";
import { Home } from "./Home";
import { Overlay } from "./Overlay";
import "./styles.css";

// Cada ventana carga la misma página; su etiqueta dice qué es.
const label = getCurrentWindow().label;
const root = document.getElementById("root")!;

if (label.startsWith("overlay-")) {
  document.body.classList.add("overlay");
  createRoot(root).render(<Overlay index={Number(label.slice(8))} />);
} else {
  createRoot(root).render(<Home />);
}
