/** Anotaciones del editor, en píxeles de imagen. Sin nada de la pantalla. */

export type Kind =
  | "arrow" | "line" | "rect" | "ellipse" | "pen" | "highlight"
  | "text" | "step" | "pixelate" | "blur" | "redact" | "erase";
export type Tool = Kind | "select" | "crop" | "text-select" | "eyedropper";
export type Point = [number, number];

export interface Item {
  id: number;
  kind: Kind;
  points: Point[];
  color: string;
  width: number;
  text?: string;
  step?: number;
}

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

/** El recorte no destruye nada: es la parte de la imagen que se ve y se exporta. */
export interface Doc {
  items: Item[];
  crop: Box | null;
  /** Cuál de las imágenes traducidas se ve; `null` es la original. */
  translation: number | null;
}

/** Cada estado es un documento nuevo que comparte los objetos sin cambios. */
export interface History {
  past: Doc[];
  doc: Doc;
  future: Doc[];
  /** Cambios seguidos con la misma clave cuentan como un solo paso. */
  key?: string;
}

export const LIMIT = 100;
export const empty: History = { past: [], doc: { items: [], crop: null, translation: null }, future: [] };

export function commit(history: History, change: Partial<Doc>, key?: string): History {
  const doc = { ...history.doc, ...change };
  if (key && history.key === key) return { ...history, doc, future: [] };
  return { past: [...history.past, history.doc].slice(-LIMIT), doc, future: [], key };
}

export function undo(history: History): History {
  const doc = history.past.at(-1);
  if (!doc) return history;
  return { past: history.past.slice(0, -1), doc, future: [history.doc, ...history.future] };
}

export function redo(history: History): History {
  const [doc, ...future] = history.future;
  if (!doc) return history;
  return { past: [...history.past, history.doc], doc, future };
}

/** Lo que impide ver algo de la original: ni se lee ni se envía al motor. */
export const hides = (item: Item) =>
  item.kind === "redact" || item.kind === "pixelate" || item.kind === "blur" || item.kind === "erase";

/** Qué está tapado: cambia si cambia lo que se puede leer de la imagen. */
export const censorKey = (items: Item[]) =>
  JSON.stringify(items.filter(hides).map((i) => [i.points, i.width]));

/** Radio del borrador mágico para un grosor dado. */
export const brushRadius = (width: number) => width * 3;

export const textSize = (width: number) => 12 + width * 3;
export const stepRadius = (width: number) => 9 + width * 2;

export function bounds(item: Item): Box {
  if (item.kind === "step") {
    const [x, y] = item.points[0];
    const r = stepRadius(item.width);
    return { x: x - r, y: y - r, width: r * 2, height: r * 2 };
  }
  if (item.kind === "text") {
    const [x, y] = item.points[0];
    const size = textSize(item.width);
    const lines = (item.text ?? "").split("\n");
    // Aproximado: basta para seleccionarlo con el ratón.
    const longest = Math.max(...lines.map((line) => line.length));
    return { x, y, width: longest * size * 0.6, height: lines.length * size * 1.25 };
  }
  const xs = item.points.map((p) => p[0]);
  const ys = item.points.map((p) => p[1]);
  const margin = item.kind === "erase" ? brushRadius(item.width) : 0;
  const x = Math.min(...xs) - margin;
  const y = Math.min(...ys) - margin;
  return { x, y, width: Math.max(...xs) + margin - x, height: Math.max(...ys) + margin - y };
}

function toSegment([px, py]: Point, [ax, ay]: Point, [bx, by]: Point) {
  const dx = bx - ax;
  const dy = by - ay;
  const length = dx * dx + dy * dy;
  const t = length ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / length)) : 0;
  return Math.hypot(px - ax - t * dx, py - ay - t * dy);
}

/** El objeto de más arriba bajo el punto. */
export function hit(items: Item[], point: Point, reach = 6): Item | null {
  for (let i = items.length - 1; i >= 0; i--) {
    const item = items[i];
    if (["arrow", "line", "pen", "erase"].includes(item.kind)) {
      const near = reach + (item.kind === "erase" ? brushRadius(item.width) : item.width / 2);
      const found = item.points.some(
        (p, j) => j > 0 && toSegment(point, item.points[j - 1], p) <= near,
      );
      if (found) return item;
      continue;
    }
    const box = bounds(item);
    if (
      point[0] >= box.x - reach && point[0] <= box.x + box.width + reach &&
      point[1] >= box.y - reach && point[1] <= box.y + box.height + reach
    ) {
      return item;
    }
  }
  return null;
}

export function moved(item: Item, dx: number, dy: number): Item {
  return { ...item, points: item.points.map(([x, y]) => [x + dx, y + dy] as Point) };
}

export const nextStep = (items: Item[]) =>
  Math.max(0, ...items.map((item) => item.step ?? 0)) + 1;

/** Tiradores en sentido horario desde arriba a la izquierda: qué bordes mueven. */
const EDGES: [string, string][] = [
  ["l", "t"], ["", "t"], ["r", "t"], ["r", ""], ["r", "b"], ["", "b"], ["l", "b"], ["l", ""],
];

export function boxHandles(box: Box): Point[] {
  const xs: Record<string, number> = { l: box.x, "": box.x + box.width / 2, r: box.x + box.width };
  const ys: Record<string, number> = { t: box.y, "": box.y + box.height / 2, b: box.y + box.height };
  return EDGES.map(([h, v]) => [xs[h], ys[v]]);
}

/** Cruzar el borde opuesto da la vuelta al rectángulo en vez de dejarlo negativo. */
export function resizeBox(box: Box, handle: number, [px, py]: Point): Box {
  const [horizontal, vertical] = EDGES[handle];
  let left = box.x;
  let right = box.x + box.width;
  let top = box.y;
  let bottom = box.y + box.height;
  if (horizontal === "l") left = px;
  if (horizontal === "r") right = px;
  if (vertical === "t") top = py;
  if (vertical === "b") bottom = py;
  return {
    x: Math.min(left, right),
    y: Math.min(top, bottom),
    width: Math.abs(right - left),
    height: Math.abs(bottom - top),
  };
}

/** El texto y los pasos cambian de tamaño con el control de grosor, no con tiradores. */
export function handles(item: Item): Point[] {
  if (item.kind === "text" || item.kind === "step" || item.kind === "erase") return [];
  if (item.kind === "arrow" || item.kind === "line") return item.points;
  return boxHandles(bounds(item));
}

/** Siempre desde el objeto original: así un trazo no se aplasta al pasar por cero. */
export function resize(item: Item, handle: number, point: Point): Item {
  if (item.kind === "arrow" || item.kind === "line") {
    return { ...item, points: item.points.map((p, i) => (i === handle ? point : p)) };
  }
  const from = bounds(item);
  const to = resizeBox(from, handle, point);
  if (item.kind !== "pen") {
    return { ...item, points: [[to.x, to.y], [to.x + to.width, to.y + to.height]] };
  }
  const map = (value: number, start: number, size: number, newStart: number, newSize: number) =>
    size ? newStart + ((value - start) / size) * newSize : value;
  return {
    ...item,
    points: item.points.map(([x, y]) => [
      map(x, from.x, from.width, to.x, to.width),
      map(y, from.y, from.height, to.y, to.height),
    ]),
  };
}

export const MIN_CROP = 8;

/** A píxeles enteros dentro de `area`; `null` si queda demasiado pequeño. */
export function snapCrop(box: Box, area: Box): Box | null {
  const x = Math.max(area.x, Math.round(box.x));
  const y = Math.max(area.y, Math.round(box.y));
  const width = Math.min(area.x + area.width, Math.round(box.x + box.width)) - x;
  const height = Math.min(area.y + area.height, Math.round(box.y + box.height)) - y;
  return width >= MIN_CROP && height >= MIN_CROP ? { x, y, width, height } : null;
}

export const ZOOM_MIN = 0.05;
export const ZOOM_MAX = 16;
export const clampZoom = (level: number) => Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, level));
