/** Texto seleccionable sobre la imagen. Las posiciones son [línea, columna]. */
import type { Box, Point } from "./model";

export interface Line extends Box {
  text: string;
  /** x de cada frontera entre caracteres: `text.length + 1` valores. */
  xs: number[];
}

export type Position = [number, number];
export type Range = [Position, Position];

export function position(lines: Line[], [x, y]: Point): Position | null {
  const distance = (line: Line) =>
    Math.max(line.y - y, 0, y - line.y - line.height) * 4 +
    Math.max(line.x - x, 0, x - line.x - line.width);
  let best = -1;
  lines.forEach((line, i) => {
    if (best < 0 || distance(line) < distance(lines[best])) best = i;
  });
  if (best < 0) return null;
  const xs = lines[best].xs;
  let column = 0;
  xs.forEach((edge, i) => {
    if (Math.abs(edge - x) < Math.abs(xs[column] - x)) column = i;
  });
  return [best, column];
}

export function wordAt(lines: Line[], [line, column]: Position): Range {
  const text = lines[line].text;
  const start = text.lastIndexOf(" ", column - 1) + 1;
  const end = text.indexOf(" ", column);
  return [[line, column === 0 ? 0 : start], [line, end < 0 ? text.length : end]];
}

export function everything(lines: Line[]): Range | null {
  if (!lines.length) return null;
  return [[0, 0], [lines.length - 1, lines[lines.length - 1].text.length]];
}

function spans(lines: Line[], range: Range) {
  const [[first, start], [last, end]] = [...range].sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  return lines.slice(first, last + 1).map((line, i) => ({
    line,
    from: i === 0 ? start : 0,
    to: i === last - first ? end : line.text.length,
  }));
}

export function selectedText(lines: Line[], range: Range | null): string {
  if (!range) return "";
  return spans(lines, range).map((s) => s.line.text.slice(s.from, s.to)).join("\n");
}

export function rects(lines: Line[], range: Range | null): Box[] {
  if (!range) return [];
  return spans(lines, range)
    .filter((s) => s.to > s.from)
    .map(({ line, from, to }) => ({
      x: line.xs[from], y: line.y, width: line.xs[to] - line.xs[from], height: line.height,
    }));
}

export interface Link {
  /** Como se lee en la imagen. */
  text: string;
  url: string;
}

const LINK = /\b(?:https?:\/\/|www\.)[^\s<>"']+|[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}/gi;

/** Las direcciones y correos que hay en el texto, sin repetir. */
export function links(lines: Line[]): Link[] {
  const found = new Map<string, Link>();
  for (const line of lines) {
    for (const [match] of line.text.matchAll(LINK)) {
      const text = match.replace(/[.,;:!?)\]}]+$/, "");
      const url = /^https?:/i.test(text)
        ? text.replace(/^https?/i, (scheme) => scheme.toLowerCase())
        : /^www\./i.test(text) ? `https://${text}` : `mailto:${text}`;
      found.set(url, { text, url });
    }
  }
  return [...found.values()];
}
