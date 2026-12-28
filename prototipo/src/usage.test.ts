import { describe, expect, it } from "vitest";
import { month } from "./usage";

describe("consumo del mes", () => {
  it("cuenta solo este mes y rellena los días sin envíos", () => {
    const usage = {
      "2026-11-30": { chars: 999 },
      "2026-12-02": { chars: 100, images: 1 },
      "2026-12-03": { chars: 50 },
    };
    const found = month(usage, "chars", new Date(2026, 11, 4));
    expect(found.total).toBe(150);
    expect(found.days.map((d) => d.value)).toEqual([0, 100, 50, 0]);
    expect(month(usage, "images", new Date(2026, 11, 4)).total).toBe(1);
  });
});
