/** La herramienta, los colores y el grosor se recuerdan de una vez a otra. */
import type { Tool } from "./model";

export interface Style {
  tool: Tool;
  drawing: string;
  /** Como en la app actual: estos no heredan el color de dibujo. */
  own: Partial<Record<Tool, string>>;
  width: number;
}

export const DEFAULT_STYLE: Style = {
  tool: "arrow", drawing: "#ff3b30", own: { highlight: "#ffcc00", redact: "#111111" }, width: 4,
};

/** Solo las de dibujar: abrir el editor no debe ponerse a leer texto o a recortar. */
const KEPT: Tool[] = [
  "arrow", "line", "rect", "ellipse", "pen", "highlight", "text", "step", "pixelate", "blur", "redact",
];
const KEY = "editorStyle";

export function parseStyle(text: string | null): Style {
  let stored: Partial<Style> = {};
  try {
    stored = JSON.parse(text ?? "{}") ?? {};
  } catch {
    // Ilegible: se usan los de siempre.
  }
  const color = (value: unknown, otherwise: string) =>
    typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value) ? value : otherwise;
  const width = Number(stored.width);
  return {
    tool: KEPT.includes(stored.tool as Tool) ? (stored.tool as Tool) : DEFAULT_STYLE.tool,
    drawing: color(stored.drawing, DEFAULT_STYLE.drawing),
    own: {
      highlight: color(stored.own?.highlight, "#ffcc00"),
      redact: color(stored.own?.redact, "#111111"),
    },
    width: width >= 1 && width <= 40 ? width : DEFAULT_STYLE.width,
  };
}

export const loadStyle = () => parseStyle(localStorage.getItem(KEY));

export function saveStyle(style: Style) {
  // Con una herramienta que no se recuerda, queda la anterior.
  const tool = KEPT.includes(style.tool) ? style.tool : loadStyle().tool;
  localStorage.setItem(KEY, JSON.stringify({ ...style, tool }));
}
