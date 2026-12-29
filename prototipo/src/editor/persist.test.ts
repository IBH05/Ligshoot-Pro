import { describe, expect, it } from "vitest";
import { empty } from "./model";
import { parse, serialize, type Translation } from "./persist";
import { censorKey } from "./model";

const translated = (target: string) => ({ image: {} as HTMLCanvasElement, lines: [], target, censors: "[]" }) as Translation;

describe("guardar anotaciones", () => {
  it("sin cambios no hay nada que guardar", () => {
    expect(serialize({ doc: empty.doc, translations: [translated("es")] })).toBeNull();
  });

  it("conserva objetos y recorte", () => {
    const doc = {
      ...empty.doc,
      items: [{ id: 3, kind: "text" as const, points: [[1, 2] as [number, number]], color: "#fff", width: 4, text: "Año ñ" }],
      crop: { x: 1, y: 1, width: 20, height: 10 },
    };
    expect(parse(serialize({ doc, translations: [] })!).doc).toEqual(doc);
  });

  it("de las traducciones solo guarda la visible, sin la imagen", () => {
    const stored = parse(serialize({ doc: { ...empty.doc, translation: 1 }, translations: [translated("es"), translated("fr")] })!);
    expect(stored.doc.translation).toBe(0);
    expect(stored.translation).toEqual({ lines: [], target: "fr", censors: "[]", clean: true, after: "[]" });
    expect(stored.seal).toBe(true);
  });

  it("rechaza un archivo ajeno", () => {
    expect(() => parse("{}")).toThrow();
    expect(() => parse("{")).toThrow();
  });
});

describe("lo tapado", () => {
  const block = { id: 1, kind: "redact" as const, color: "#111111", width: 4, points: [[1, 1], [5, 5]] as [number, number][] };
  const shown = (censors: string) =>
    parse(serialize({ doc: { ...empty.doc, items: [block], translation: 0 }, translations: [{ ...translated("es"), censors }] })!)
      .translation!;

  it("marca si la traducción se hizo con lo mismo tapado", () => {
    expect(shown(censorKey([block]))).toMatchObject({ clean: true, after: "[]" });
    expect(shown("[]").clean).toBe(false);
  });
});
