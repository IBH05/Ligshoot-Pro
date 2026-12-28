/** Guardar y recuperar lo hecho sobre una captura del historial. */
import { invoke } from "@tauri-apps/api/core";
import { censorKey, type Box, type Doc } from "./model";
import type { Line } from "./textlayer";

export interface Block extends Box {
  original: string;
}

export interface Translation {
  image: HTMLCanvasElement;
  lines: Line[];
  /** Los párrafos traducidos y lo que decían; falta en traducciones antiguas. */
  blocks?: Block[];
  target: string;
  /** Censuras que había al traducir. */
  censors: string;
}

export interface Work {
  doc: Doc;
  translations: Translation[];
}

type Stored = {
  doc: Doc;
  /** Lo tapado se graba en la imagen al cerrar (lo hace `history::seal`). */
  seal?: boolean;
  /** `clean`: se tradujo con lo mismo tapado; `after`: las censuras tras grabar. */
  translation: (Omit<Translation, "image"> & { clean?: boolean; after?: string }) | null;
};

/** De las traducciones solo se guarda la que está a la vista. `null`: nada que guardar. */
export function serialize({ doc, translations }: Work): string | null {
  const shown = doc.translation === null ? null : translations[doc.translation];
  if (!doc.items.length && !doc.crop && !shown) return null;
  const stored: Stored = {
    seal: true,
    doc: { ...doc, translation: shown ? 0 : null },
    translation: shown
      ? {
          lines: shown.lines, blocks: shown.blocks, target: shown.target, censors: shown.censors,
          clean: shown.censors === censorKey(doc.items),
          after: censorKey(doc.items.filter((item) => item.kind !== "redact")),
        }
      : null,
  };
  return JSON.stringify(stored);
}

/** Lanza un error si el texto no es lo que escribió `serialize`. */
export function parse(text: string): Stored {
  const stored = JSON.parse(text) as Stored;
  if (!Array.isArray(stored?.doc?.items)) throw new Error("Anotaciones ilegibles");
  return stored;
}

async function toCanvas(png: ArrayBuffer) {
  const bitmap = await createImageBitmap(new Blob([png], { type: "image/png" }));
  const canvas = document.createElement("canvas");
  canvas.width = bitmap.width;
  canvas.height = bitmap.height;
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0);
  return canvas;
}

// Las escrituras van en fila: una antigua nunca pisa a una más nueva.
let queue: Promise<unknown> = Promise.resolve();
// Solo la última: es una imagen entera.
let written: { id: number; image: HTMLCanvasElement } | null = null;

export function store(id: number, work: Work): Promise<void> {
  const next = queue.then(async () => {
    const edits = serialize(work);
    const image = work.doc.translation === null ? null : work.translations[work.doc.translation]?.image;
    if (image && (written?.id !== id || written.image !== image)) {
      const blob = await new Promise<Blob | null>((done) => image.toBlob(done, "image/png"));
      if (!blob) throw new Error("No se pudo codificar la traducción");
      await invoke("history_image_save", new Uint8Array(await blob.arrayBuffer()), {
        headers: { id: String(id) },
      });
      written = { id, image };
    }
    if (edits === null) written = null; // se borra también la imagen
    await invoke("history_edits_save", { id, edits });
  });
  queue = next.catch(() => undefined);
  return next;
}

/** Graba lo tapado, después de las escrituras pendientes. */
export function seal(id: number): Promise<void> {
  const next = queue.then(async () => {
    await invoke("history_seal", { id });
    written = null;
  });
  queue = next.catch(() => undefined);
  return next;
}

/** `null` si esa captura no tiene nada guardado. */
export async function load(id: number): Promise<Work | null> {
  await queue;
  const text = await invoke<string | null>("history_edits", { id });
  if (!text) return null;
  const { doc, translation } = parse(text);
  if (!translation) return { doc: { ...doc, translation: null }, translations: [] };
  const image = await toCanvas(await invoke<ArrayBuffer>("history_image", { id }));
  written = { id, image };
  return { doc: { ...doc, translation: 0 }, translations: [{ ...translation, image }] };
}
