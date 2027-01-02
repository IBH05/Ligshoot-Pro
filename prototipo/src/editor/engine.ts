import { Channel, invoke } from "@tauri-apps/api/core";
import type { Block } from "./persist";
import type { Line } from "./textlayer";

export interface Reply {
  lines: Line[];
  blocks?: Block[];
  boxes: [number, number, number, number][];
  /** Avisos, p. ej. que Azure no respondió y se usó otra cosa. */
  notice?: string;
}

export interface Models {
  supported: boolean;
  /** Los idiomas de la rápida, con los MB de cada descarga. */
  languages: { code: string; name: string; size: number; installed: boolean }[];
  /** Lo que se está descargando, o `null`. */
  target: string | null;
  percent: number;
  error: string;
  advanced: {
    supported: boolean;
    installed: boolean;
    /** MB de descarga y de memoria. */
    size: number;
    memory: number;
    light: boolean;
    device: string;
    /** Segundos por frase medidos en este equipo. */
    seconds: number | null;
  };
}

export const LANGUAGES = [
  ["es", "Español"], ["en", "Inglés"], ["fr", "Francés"],
  ["de", "Alemán"], ["it", "Italiano"], ["pt", "Portugués"],
];
/** A qué idioma se tradujo la última vez, en la captura o en el editor. */
export const savedLanguage = () =>
  LANGUAGES.find(([code]) => code === localStorage.getItem("language"))?.[0] ?? "es";
export const saveLanguage = (code: string) => localStorage.setItem("language", code);

/** Cuándo usar la avanzada; sin descargar, el motor lo ignora. */
export type AdvancedMode = "auto" | "always" | "off";
export const advancedMode = (): AdvancedMode => {
  const saved = localStorage.getItem("advanced");
  return saved === "always" || saved === "off" ? saved : "auto";
};
export const setAdvancedMode = (mode: AdvancedMode) => localStorage.setItem("advanced", mode);
/** Lo que entiende el motor. */
export const advancedRequest = () => (advancedMode() === "off" ? false : advancedMode());

/** Una traducción a medias: la imagen con los párrafos que ya están. */
export interface Halfway {
  image: HTMLCanvasElement;
  done: number;
  total: number;
  /** Ya está todo traducido con la rápida y ahora se va mejorando: se puede usar tal cual. */
  usable: boolean;
  lines: Line[];
  blocks: Block[];
}

function unpack(buffer: ArrayBuffer) {
  const length = new DataView(buffer).getUint32(0, true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, length)));
  return { json, pixels: new Uint8ClampedArray(buffer.slice(4 + length)) };
}

/** Copia de `under` con el trozo que trae el avance. */
function patched(under: HTMLCanvasElement, buffer: ArrayBuffer): Halfway {
  const { json, pixels } = unpack(buffer);
  const image = document.createElement("canvas");
  image.width = under.width;
  image.height = under.height;
  const context = image.getContext("2d")!;
  context.drawImage(under, 0, 0);
  context.putImageData(new ImageData(pixels, json.width, json.height), json.x, json.y);
  const { done, total, usable = false, lines = [], blocks = [] } = json;
  return { image, done, total, usable, lines, blocks };
}

/** Quien ha leído o traducido hace poco seguramente lo repita. */
const HABIT_MS = 2 * 60 * 60 * 1000;
export const usesText = (now = Date.now()) => now - Number(localStorage.getItem("textUsed")) < HABIT_MS;

/** Con esto falla lo que se cancela. */
export const CANCELLED = "Cancelado";

/** Manda una petición al motor de Python. La respuesta: longitud, JSON y, si hay, imagen.
 *  Al cancelar con `signal` falla en el acto y el motor deja lo que estuviera haciendo. */
export async function askEngine<T = Reply>(
  request: Record<string, unknown>,
  images: HTMLCanvasElement[] = [],
  onProgress?: (partial: Halfway) => void,
  signal?: AbortSignal,
) {
  if (signal?.aborted) throw CANCELLED;
  if (images.length && request.cmd !== "warm") localStorage.setItem("textUsed", String(Date.now()));
  const id = crypto.randomUUID();
  const parts = images.map((c) => c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data);
  const body = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
  parts.reduce((offset, part) => (body.set(part, offset), offset + part.length), 0);
  const { width, height } = images[0] ?? { width: 0, height: 0 };
  const headers: Record<string, string> = { request: JSON.stringify({ ...request, id, width, height }) };
  let finished = false;
  if (onProgress) {
    let shown = images[0];
    const channel = new Channel<ArrayBuffer>((buffer) => {
      if (finished) return; // un avance que llega tarde no pisa el resultado
      const partial = patched(shown, buffer);
      shown = partial.image;
      onProgress(partial);
    });
    headers.progress = channel.toJSON();
  }
  const cancelled = new Promise<never>((_, fail) => signal?.addEventListener("abort", () => {
    if (finished) return;
    finished = true;
    void invoke("text_cancel", { id });
    fail(CANCELLED);
  }));
  const answer = await Promise.race([
    invoke<ArrayBuffer>("text_engine", body, { headers }).finally(() => (finished = true)),
    cancelled,
  ]);
  const { json, pixels } = unpack(answer) as { json: T; pixels: Uint8ClampedArray<ArrayBuffer> };
  let image: HTMLCanvasElement | null = null;
  if (pixels.length) {
    image = document.createElement("canvas");
    image.width = width;
    image.height = height;
    image.getContext("2d")!.putImageData(new ImageData(pixels, width, height), 0, 0);
  }
  return { ...json, image };
}
