/** Borrador mágico: rellena una zona a partir de lo que la rodea. */
import type { Point } from "./model";

/** Los píxeles a menos de `radius` del trazo. */
export function strokeMask(width: number, height: number, points: Point[], radius: number) {
  const mask = new Uint8Array(width * height);
  points.forEach((from, i) => {
    const to = points[i + 1] ?? from;
    const [ax, ay] = from;
    const dx = to[0] - ax;
    const dy = to[1] - ay;
    const length = dx * dx + dy * dy;
    const right = Math.min(width - 1, Math.ceil(Math.max(ax, to[0]) + radius));
    const bottom = Math.min(height - 1, Math.ceil(Math.max(ay, to[1]) + radius));
    for (let y = Math.max(0, Math.floor(Math.min(ay, to[1]) - radius)); y <= bottom; y++) {
      for (let x = Math.max(0, Math.floor(Math.min(ax, to[0]) - radius)); x <= right; x++) {
        const t = length ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / length)) : 0;
        if (Math.hypot(x - ax - t * dx, y - ay - t * dy) <= radius) mask[y * width + x] = 1;
      }
    }
  });
  return mask;
}

const NEAR: [number, number, number][] = [];
for (let dy = -3; dy <= 3; dy++) {
  for (let dx = -3; dx <= 3; dx++) {
    if (dx || dy) NEAR.push([dx, dy, 1 / (dx * dx + dy * dy)]);
  }
}
const SIDES: [number, number][] = [[1, 0], [-1, 0], [0, 1], [0, -1]];
const SMOOTHING = 40;

/**
 * Cambia en `rgba` los píxeles marcados. Primero entra desde el borde hacia
 * dentro copiando la media de lo ya conocido; luego suaviza el relleno.
 */
export function inpaint(rgba: Uint8ClampedArray, width: number, height: number, mask: Uint8Array) {
  const known = new Uint8Array(mask.length);
  const queued = new Uint8Array(mask.length);
  const order: number[] = [];
  const inside = (x: number, y: number) => x >= 0 && y >= 0 && x < width && y < height;
  const enqueue = (x: number, y: number) => {
    const at = y * width + x;
    if (inside(x, y) && mask[at] && !queued[at]) {
      queued[at] = 1;
      order.push(at);
    }
  };
  for (let at = 0; at < mask.length; at++) known[at] = mask[at] ? 0 : 1;
  for (let at = 0; at < mask.length; at++) {
    if (mask[at]) continue;
    for (const [dx, dy] of SIDES) enqueue((at % width) + dx, Math.floor(at / width) + dy);
  }
  for (let next = 0; next < order.length; next++) {
    const at = order[next];
    const x = at % width;
    const y = Math.floor(at / width);
    let total = 0;
    const sum = [0, 0, 0];
    for (const [dx, dy, weight] of NEAR) {
      const other = at + dy * width + dx;
      if (!inside(x + dx, y + dy) || !known[other]) continue;
      total += weight;
      for (let c = 0; c < 3; c++) sum[c] += rgba[other * 4 + c] * weight;
    }
    for (let c = 0; c < 3; c++) rgba[at * 4 + c] = sum[c] / total;
    known[at] = 1;
    for (const [dx, dy] of SIDES) enqueue(x + dx, y + dy);
  }
  for (let pass = 0; pass < SMOOTHING; pass++) {
    for (const at of order) {
      const x = at % width;
      const y = Math.floor(at / width);
      for (let c = 0; c < 3; c++) {
        let total = 0;
        let count = 0;
        for (const [dx, dy] of SIDES) {
          if (!inside(x + dx, y + dy)) continue;
          total += rgba[(at + dy * width + dx) * 4 + c];
          count++;
        }
        rgba[at * 4 + c] = total / count;
      }
    }
  }
}
