import { describe, expect, it } from "vitest";
import { DEFAULT_STYLE, parseStyle } from "./style";

describe("preferencias del editor", () => {
  it("sin nada o con basura, las de siempre", () => {
    for (const text of [null, "", "{", "null", '{"tool":"crop","drawing":"rojo","width":999}']) {
      expect(parseStyle(text)).toEqual(DEFAULT_STYLE);
    }
  });

  it("recupera lo elegido", () => {
    const chosen = { ...DEFAULT_STYLE, tool: "rect" as const, drawing: "#34c759", width: 9 };
    expect(parseStyle(JSON.stringify(chosen))).toEqual(chosen);
  });
});
