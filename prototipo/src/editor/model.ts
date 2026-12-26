/** Anotaciones del editor, en píxeles de imagen. Sin nada de la pantalla. */

export type Kind =
  | "arrow" | "rect" | "ellipse" | "pen" | "highlight"
  | "text" | "step" | "pixelate" | "redact";
export type Tool = Kind | "select";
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

/** Cada estado es una lista nueva que comparte los objetos sin cambios. */
export interface History {
  past: Item[][];
  items: Item[];
  future: Item[][];
  /** Cambios seguidos con la misma clave cuentan como un solo paso. */
  key?: string;
}

export const LIMIT = 100;
export const empty: History = { past: [], items: [], future: [] };

export function commit(history: History, items: Item[], key?: string): History {
  if (key && history.key === key) return { ...history, items, future: [] };
  return { past: [...history.past, history.items].slice(-LIMIT), items, future: [], key };
}

export function undo(history: History): History {
  const items = history.past.at(-1);
  if (!items) return history;
  return { past: history.past.slice(0, -1), items, future: [history.items, ...history.future] };
}

export function redo(history: History): History {
  const [items, ...future] = history.future;
  if (!items) return history;
  return { past: [...history.past, history.items], items, future };
}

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
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return { x, y, width: Math.max(...xs) - x, height: Math.max(...ys) - y };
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
    if (item.kind === "arrow" || item.kind === "pen") {
      const near = reach + item.width / 2;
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
