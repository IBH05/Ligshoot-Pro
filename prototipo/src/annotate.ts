/** Anotar sobre la selección, sin abrir el editor. Las posiciones son físicas, de escritorio. */
import { invoke } from "@tauri-apps/api/core";
import { emit } from "@tauri-apps/api/event";
import { advancedRequest, askEngine, usesText, type Halfway } from "./editor/engine";
import { bounds, empty, hides, moved, type Item, type Kind } from "./editor/model";
import { serialize } from "./editor/persist";
import { render } from "./editor/render";
import type { Line } from "./editor/textlayer";
import type { Rect } from "./types";

/** Se eligen con números: las letras ya eligen regiones (A, R, C). */
export const TOOLS: [Kind, string, string][] = [
  ["arrow", "1", "Flecha"],
  ["rect", "2", "Rectángulo"],
  ["pen", "3", "Lápiz"],
  ["highlight", "4", "Resaltar"],
  ["step", "5", "Pasos numerados"],
  ["redact", "6", "Bloque sólido para ocultar"],
];
export const COLORS = ["#ff3b30", "#ffcc00", "#34c759", "#0a84ff"];
export const WIDTH = 4;

export const colorFor = (kind: Kind, chosen: string) =>
  kind === "highlight" ? "#ffcc00" : kind === "redact" ? "#111111" : chosen;

/** Lo dibujado se ve en todos los monitores: una región puede cruzar varios. */
export const share = (items: Item[]) => void emit("annotations", items);

function canvas(width: number, height: number) {
  const output = document.createElement("canvas");
  output.width = width;
  output.height = height;
  return output;
}

/** La región elegida, tal como se capturó. */
async function regionImage(rect: Rect) {
  const image = canvas(rect.width, rect.height);
  const pixels = new Uint8ClampedArray(await invoke<ArrayBuffer>("region_image"));
  image.getContext("2d")!.putImageData(new ImageData(pixels, rect.width, rect.height), 0, 0);
  return image;
}

/** `image` (la región) con lo dibujado encima; `items` en posiciones de escritorio. */
function annotated(image: HTMLCanvasElement, rect: Rect, items: Item[]) {
  const output = canvas(image.width, image.height);
  const local = items.map((item) => moved(item, -rect.x, -rect.y));
  render(output.getContext("2d")!, image, local, { x: 0, y: 0, width: image.width, height: image.height });
  return output;
}

/** Lee el texto de la región sin abrir el editor ni guardar nada. */
export async function readRegion(rect: Rect, items: Item[], offline: boolean, signal: AbortSignal) {
  const covered = annotated(await regionImage(rect), rect, items.filter(hides));
  const found = await askEngine({ cmd: "ocr", offline }, [covered], undefined, signal);
  return { text: plain(found.lines), notice: found.notice };
}

/** Con más píxeles, leer por adelantado ocuparía el equipo varios segundos. */
const AHEAD_PIXELS = 2_500_000;

/** Va abriendo el motor y leyendo la región mientras se decide qué hacer con ella.
 *  Solo si se viene usando el texto: el motor abierto ocupa memoria. Nunca lee fuera del equipo. */
export async function readAhead(rect: Rect, items: Item[], target: string, offline: boolean, signal: AbortSignal) {
  if (!usesText()) return;
  const images = rect.width * rect.height > AHEAD_PIXELS ? []
    : [annotated(await regionImage(rect), rect, items.filter(hides))];
  await askEngine({ cmd: "warm", target, offline, advanced: advancedRequest() }, images, undefined, signal);
}

/** La región con su texto traducido a `target` dibujado encima. */
export async function translateRegion(
  rect: Rect, items: Item[], target: string, offline: boolean,
  onProgress: (partial: Halfway) => void, signal: AbortSignal,
) {
  const image = await regionImage(rect);
  const covered = annotated(image, rect, items.filter(hides));
  const request = { cmd: "translate", target, offline, advanced: advancedRequest() };
  const found = await askEngine(request, [image, covered], onProgress, signal);
  return { text: plain(found.lines), image: found.image!, notice: found.notice };
}

export const plain = (lines: Line[]) =>
  [...lines].sort((a, b) => a.y - b.y || a.x - b.x).map((line) => line.text).join("\n");

/** Manda a Google Lens la región como se ve. */
export async function lensRegion(rect: Rect, items: Item[], translated?: HTMLCanvasElement) {
  const output = annotated(translated ?? await regionImage(rect), rect, items);
  const shrink = Math.min(1, 1600 / Math.max(output.width, output.height));
  const small = canvas(Math.max(1, Math.round(output.width * shrink)), Math.max(1, Math.round(output.height * shrink)));
  const context = small.getContext("2d")!;
  context.imageSmoothingQuality = "high";
  context.drawImage(output, 0, 0, small.width, small.height);
  const png = await new Promise<Blob | null>((done) => small.toBlob(done, "image/png"));
  if (!png) throw "No se pudo preparar la imagen";
  await invoke("lens", new Uint8Array(await png.arrayBuffer()));
}

/** Copia, guarda o fija la región, con la traducción y lo dibujado si los hay. */
export async function finish(rect: Rect, items: Item[], save: boolean, pin: boolean, translated?: HTMLCanvasElement) {
  if (!items.length && !translated) return invoke("accept", { save, pin });
  const local = items.map((item) => moved(item, -rect.x, -rect.y));
  const output = annotated(translated ?? await regionImage(rect), rect, items);
  const drawn = output.getContext("2d")!.getImageData(0, 0, rect.width, rect.height).data;
  // Lo tapado con el bloque se graba en la imagen del historial; el resto se
  // guarda aparte, para poder cambiarlo en el editor.
  const hide = local.filter((item) => item.kind === "redact").map((item) => {
    const box = bounds(item);
    const x = Math.floor(box.x);
    const y = Math.floor(box.y);
    return [x, y, Math.ceil(box.x + box.width) - x, Math.ceil(box.y + box.height) - y].join(",");
  }).join(";");
  const rest = local.filter((item) => item.kind !== "redact");
  const edits = serialize({ doc: { ...empty.doc, items: rest }, translations: [] }) ?? "";
  return invoke("accept_drawn", new Uint8Array(drawn.buffer), {
    headers: { save: String(save), pin: String(pin), edits, hide },
  });
}
