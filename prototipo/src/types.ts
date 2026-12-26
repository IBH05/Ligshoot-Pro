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
}

export interface Report {
  id: number;
  width: number;
  height: number;
  captureMs: number;
  visibleMs: number | null;
  path: string | null;
  error: string | null;
}

export interface State {
  hotkey: string;
  hotkeyError: string | null;
  memoryMb: number | null;
  reports: Report[];
}
