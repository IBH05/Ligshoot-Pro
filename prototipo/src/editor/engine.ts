import { invoke } from "@tauri-apps/api/core";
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
  installed: Record<string, boolean>;
  /** MB de cada sentido. */
  size: number;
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

/** Encendida salvo que se apague; sin descargar, el motor la ignora. */
export const advancedOn = () => localStorage.getItem("advanced") !== "0";
export const setAdvanced = (on: boolean) => localStorage.setItem("advanced", on ? "1" : "0");

/** Manda una petición al motor de Python. La respuesta: longitud, JSON y, si hay, imagen. */
export async function askEngine<T = Reply>(request: Record<string, unknown>, images: HTMLCanvasElement[] = []) {
  const parts = images.map((c) => c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data);
  const body = new Uint8Array(parts.reduce((total, part) => total + part.length, 0));
  parts.reduce((offset, part) => (body.set(part, offset), offset + part.length), 0);
  const { width, height } = images[0] ?? { width: 0, height: 0 };
  const buffer = await invoke<ArrayBuffer>("text_engine", body, {
    headers: { request: JSON.stringify({ ...request, width, height }) },
  });
  const length = new DataView(buffer).getUint32(0, true);
  const json = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, length))) as T;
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
