import { describe, expect, it } from "vitest";
import { everything, position, rects, selectedText, wordAt, type Line, links } from "./textlayer";

/** Letras de 10 px de ancho: las posiciones se calculan de cabeza. */
const line = (text: string, y: number): Line => ({
  text, x: 0, y, width: text.length * 10, height: 20,
  xs: Array.from({ length: text.length + 1 }, (_, i) => i * 10),
});
const lines = [line("hola mundo", 0), line("adiós", 40)];

describe("texto sobre la imagen", () => {
  it("elige la línea y la frontera más cercanas", () => {
    expect(position(lines, [42, 5])).toEqual([0, 4]);
    expect(position(lines, [500, 45])).toEqual([1, 5]);
    expect(position([], [0, 0])).toBeNull();
  });

  it("copia a través de líneas, se arrastre en el sentido que sea", () => {
    expect(selectedText(lines, [[1, 3], [0, 5]])).toBe("mundo\nadi");
    expect(selectedText(lines, everything(lines))).toBe("hola mundo\nadiós");
    expect(selectedText(lines, null)).toBe("");
  });

  it("doble clic: la palabra entera", () => {
    expect(selectedText(lines, wordAt(lines, [0, 7]))).toBe("mundo");
    expect(selectedText(lines, wordAt(lines, [0, 0]))).toBe("hola");
  });

  it("los rectángulos siguen a las letras", () => {
    expect(rects(lines, [[0, 5], [0, 10]])).toEqual([{ x: 50, y: 0, width: 50, height: 20 }]);
  });
});

describe("enlaces", () => {
  const line = (text: string) => ({ text, x: 0, y: 0, width: 0, height: 0, xs: [] });

  it("encuentra páginas y correos, sin la puntuación ni repetidos", () => {
    const found = links([
      line("Mira (https://ejemplo.com/a?b=1&c=2). O www.ejemplo.es,"),
      line("escribe a ana.perez@ejemplo.com. Https://ejemplo.com/a?b=1&c=2"),
    ]);
    expect(found.map((l) => l.url)).toEqual([
      "https://ejemplo.com/a?b=1&c=2", "https://www.ejemplo.es", "mailto:ana.perez@ejemplo.com",
    ]);
  });

  it("no inventa nada en texto corriente", () => {
    expect(links([line("Ventas de 3.5 millones, ver pág. 2 @ todos file:///c:/a")])).toEqual([]);
  });
});
