import { invoke } from "@tauri-apps/api/core";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { createRoot } from "react-dom/client";
import { Home } from "./Home";
import { startLook } from "./look";
import { Overlay } from "./Overlay";
import { Pin } from "./Pin";
import { Speller } from "./Speller";
import { Timer } from "./Timer";
import "@fontsource-variable/inter/opsz.css";
import "./styles.css";

// Lo que falle en la interfaz también va al registro.
const report = (problem: unknown) => void invoke("log_error", { message: String(problem) });
addEventListener("error", (event) => report(event.message));
addEventListener("unhandledrejection", (event) => report(event.reason));

// Cada ventana carga la misma página; su etiqueta dice qué es.
const label = getCurrentWindow().label;
const root = document.getElementById("root")!;
startLook(label === "main" || label === "corrector");

if (label.startsWith("overlay-")) {
  document.body.classList.add("overlay");
  createRoot(root).render(<Overlay index={Number(label.slice(8))} />);
} else if (label.startsWith("pin-")) {
  createRoot(root).render(<Pin id={Number(label.slice(4))} />);
} else if (label === "corrector") {
  createRoot(root).render(<Speller />);
} else if (label === "timer") {
  createRoot(root).render(<Timer />);
} else {
  createRoot(root).render(<Home />);
}
