import { getCurrentWindow } from "@tauri-apps/api/window";

export type Theme = "system" | "light" | "dark";
export interface Look {
  theme: Theme;
  /** Cuánto tiñe el cristal: 0, casi transparente; 100, opaco y sin desenfoque. */
  glass: number;
}

const KEY = "look";
const DEFAULT: Look = { theme: "system", glass: 20 };

/** Lo guardado puede ser de otra versión: lo que no valga se cambia por lo normal. */
export function parseLook(text: string | null): Look {
  try {
    const { theme, glass } = JSON.parse(text ?? "{}");
    return {
      theme: ["system", "light", "dark"].includes(theme) ? theme : DEFAULT.theme,
      glass: Number.isFinite(glass) ? Math.min(100, Math.max(0, glass)) : DEFAULT.glass,
    };
  } catch {
    return DEFAULT;
  }
}

export const savedLook = () => parseLook(localStorage.getItem(KEY));

const light = matchMedia("(prefers-color-scheme: light)");
/** Windows permite quitar las transparencias o pedir más contraste. */
const plain = ["(prefers-reduced-transparency: reduce)", "(prefers-contrast: more)"].map((query) => matchMedia(query));
/** Lo que va sobre la pantalla atenuada es siempre oscuro, como los controles de la cámara. */
let framed = true;

function apply({ theme, glass }: Look) {
  const root = document.documentElement;
  const system = light.matches ? "light" : "dark";
  root.dataset.theme = !framed ? "dark" : theme === "system" ? system : theme;
  root.toggleAttribute("data-solid", glass >= 100 || plain.some((query) => query.matches));
  root.style.setProperty("--tint", String(glass / 100));
}

/** El marco de la ventana lo pinta Windows: que vaya a juego. */
const frame = (theme: Theme) =>
  void getCurrentWindow().setTheme(theme === "system" ? null : theme).catch(() => undefined);

export function saveLook(look: Look) {
  const before = savedLook().theme;
  localStorage.setItem(KEY, JSON.stringify(look));
  apply(look);
  if (look.theme !== before) frame(look.theme);
}

/** Al abrir cada ventana; los cambios hechos en otra llegan solos. */
export function startLook(withFrame: boolean) {
  framed = withFrame;
  const look = savedLook();
  apply(look);
  if (framed && look.theme !== "system") frame(look.theme);
  for (const query of [light, ...plain]) query.addEventListener("change", () => apply(savedLook()));
  addEventListener("storage", (event) => {
    if (event.key !== KEY) return;
    apply(savedLook());
    if (framed) frame(savedLook().theme);
  });
  // Si no, la primera barra sale un instante con otra letra.
  void document.fonts.load("600 13px 'Inter Variable'");
}
