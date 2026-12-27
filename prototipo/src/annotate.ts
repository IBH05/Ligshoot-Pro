/** Anotar sobre la selección, sin abrir el editor. Las posiciones son físicas, de escritorio. */
import { invoke } from "@tauri-apps/api/core";
import { emit } from "@tauri-apps/api/event";
import { bounds, empty, moved, type Item, type Kind } from "./editor/model";
import { serialize } from "./editor/persist";
import { render } from "./editor/render";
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

/** Copia, guarda o fija la región, con lo dibujado encima si lo hay. */
export async function finish(rect: Rect, items: Item[], save: boolean, pin: boolean) {
  if (!items.length) return invoke("accept", { save, pin });
  const local = items.map((item) => moved(item, -rect.x, -rect.y));
  const image = document.createElement("canvas");
  image.width = rect.width;
  image.height = rect.height;
  const context = image.getContext("2d")!;
  const pixels = new Uint8ClampedArray(await invoke<ArrayBuffer>("region_image"));
  context.putImageData(new ImageData(pixels, rect.width, rect.height), 0, 0);
  const base = document.createElement("canvas");
  base.width = rect.width;
  base.height = rect.height;
  base.getContext("2d")!.drawImage(image, 0, 0);
  render(context, base, local, { x: 0, y: 0, width: rect.width, height: rect.height });
  const drawn = context.getImageData(0, 0, rect.width, rect.height).data;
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
