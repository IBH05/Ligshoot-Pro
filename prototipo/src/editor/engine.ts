import { invoke } from "@tauri-apps/api/core";
import type { Line } from "./textlayer";

/** Manda imágenes al motor de Python. La respuesta: longitud, JSON y, si hay, imagen. */
export async function askEngine(request: Record<string, unknown>, images: HTMLCanvasElement[]) {
  const parts = images.map((c) => c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data);
  const body = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
  parts.reduce((offset, part) => (body.set(part, offset), offset + part.length), 0);
  const { width, height } = images[0];
  const buffer = await invoke<ArrayBuffer>("text_engine", body, {
    headers: { request: JSON.stringify({ ...request, width, height }) },
  });
  const length = new DataView(buffer).getUint32(0, true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, length))) as {
    lines: Line[];
  };
  let image: HTMLCanvasElement | null = null;
  if (buffer.byteLength > 4 + length) {
    image = document.createElement("canvas");
    image.width = width;
    image.height = height;
    const pixels = new ImageData(new Uint8ClampedArray(buffer.slice(4 + length)), width, height);
    image.getContext("2d")!.putImageData(pixels, 0, 0);
  }
  return { lines: json.lines, image };
}
