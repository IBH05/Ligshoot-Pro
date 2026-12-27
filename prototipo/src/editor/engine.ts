import { invoke } from "@tauri-apps/api/core";
import type { Line } from "./textlayer";

export interface Reply {
  lines: Line[];
  /** El texto leído, con los renglones de cada párrafo unidos. */
  paragraphs?: string[];
  boxes: [number, number, number, number][];
}

export interface Models {
  supported: boolean;
  installed: Record<string, boolean>;
  /** MB de cada sentido. */
  size: number;
  /** Lo que se está descargando, o `null`. */
  target: string | null;
  percent: number;
  error: string;
}

async function send<T>(request: Record<string, unknown>, body: Uint8Array) {
  const buffer = await invoke<ArrayBuffer>("text_engine", body, {
    headers: { request: JSON.stringify(request) },
  });
  const length = new DataView(buffer).getUint32(0, true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, length))) as T;
  return { json, buffer, length };
}

/** El texto va en el cuerpo: las cabeceras solo admiten ASCII. */
export async function translateText(text: string, target: string, offline: boolean) {
  const request = { cmd: "translate_text", target, offline };
  return (await send<{ text: string }>(request, new TextEncoder().encode(text))).json.text;
}

/** Manda una petición al motor de Python. La respuesta: longitud, JSON y, si hay, imagen. */
export async function askEngine<T = Reply>(request: Record<string, unknown>, images: HTMLCanvasElement[] = []) {
  const parts = images.map((c) => c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data);
  const body = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
  parts.reduce((offset, part) => (body.set(part, offset), offset + part.length), 0);
  const { width, height } = images[0] ?? { width: 0, height: 0 };
  const { json, buffer, length } = await send<T>({ ...request, width, height }, body);
  let image: HTMLCanvasElement | null = null;
  if (buffer.byteLength > 4 + length) {
    image = document.createElement("canvas");
    image.width = width;
    image.height = height;
    const pixels = new ImageData(new Uint8ClampedArray(buffer.slice(4 + length)), width, height);
    image.getContext("2d")!.putImageData(pixels, 0, 0);
  }
  return { ...json, image };
}
