import { describe, expect, it } from "vitest";
import { inpaint, strokeMask } from "./inpaint";

/** Imagen gris cuyo tono sale de `shade(x)`. */
function image(width: number, height: number, shade: (x: number) => number) {
  const rgba = new Uint8ClampedArray(width * height * 4).fill(255);
  for (let at = 0; at < width * height; at++) rgba.fill(shade(at % width), at * 4, at * 4 + 3);
  return rgba;
}

describe("borrador mágico", () => {
  it("la máscara cubre el trazo con su grosor", () => {
    const mask = strokeMask(10, 5, [[2, 2], [6, 2]], 1);
    expect([mask[2 * 10 + 2], mask[1 * 10 + 4], mask[2 * 10 + 7]]).toEqual([1, 1, 1]);
    expect([mask[0], mask[2 * 10 + 8], mask[4 * 10 + 4]]).toEqual([0, 0, 0]);
    expect(strokeMask(4, 4, [[1, 1]], 0).reduce((a, b) => a + b)).toBe(1);
  });

  it("sobre un fondo liso no deja rastro", () => {
    const rgba = image(30, 30, () => 200);
    const mask = strokeMask(30, 30, [[15, 15]], 6);
    mask.forEach((hole, at) => hole && rgba.fill(0, at * 4, at * 4 + 3));
    inpaint(rgba, 30, 30, mask);
    expect([...rgba].filter((v, i) => i % 4 !== 3 && v !== 200)).toEqual([]);
  });

  it("sigue un degradado", () => {
    const rgba = image(40, 20, (x) => x * 5);
    inpaint(rgba, 40, 20, strokeMask(40, 20, [[20, 0], [20, 19]], 4));
    expect(Math.abs(rgba[(10 * 40 + 20) * 4] - 100)).toBeLessThan(5);
  });

  it("llega hasta el borde de la imagen", () => {
    const rgba = image(10, 10, () => 90);
    rgba.fill(0, 0, 3);
    inpaint(rgba, 10, 10, strokeMask(10, 10, [[0, 0]], 2));
    expect(rgba[0]).toBe(90);
  });
});
