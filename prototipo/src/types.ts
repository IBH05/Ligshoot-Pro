/** Coordenadas en píxeles físicos del escritorio virtual. */
export interface Rect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface Shot {
  id: number;
  monitors: Rect[];
}

export interface Selection {
  cursor: [number, number];
  rect: Rect | null;
  dragging: boolean;
  /** Hay una región soltada, esperando que se acepte. */
  pending: boolean;
  /** Lo que elegiría un clic, mientras no haya región. */
  hover: Rect | null;
  /** Lo que se ve de cada monitor: la esquina, en píxeles de escritorio. */
  views?: { zoom: number; x: number; y: number }[];
}

export interface Report {
  id: number;
  width: number;
  height: number;
  captureMs: number;
  visibleMs: number | null;
  path: string | null;
  error: string | null;
  /** Su identificador en el historial. */
  entry: number | null;
  /** No está en disco: el historial estaba desactivado. */
  temporary: boolean;
  pinned: boolean;
  annotated: boolean;
}

/** Una captura guardada; `id` son los milisegundos en que se hizo. */
export interface Entry {
  id: number;
  width: number;
  height: number;
  /** Tiene anotaciones guardadas. */
  edited: boolean;
  /** Solo en memoria: no se le guardan las anotaciones. */
  temporary?: boolean;
}

export interface State {
  hotkey: string;
  hotkeyError: string | null;
  memoryMb: number | null;
  reports: Report[];
}
