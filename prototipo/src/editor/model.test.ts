import { describe, expect, it } from "vitest";
import { commit, empty, hit, moved, nextStep, redo, undo, type Item } from "./model";

const item = (id: number, extra: Partial<Item> = {}): Item => ({
  id, kind: "rect", points: [[10, 10], [50, 40]], color: "#000", width: 4, ...extra,
});

describe("historial", () => {
  it("deshace y rehace", () => {
    const two = commit(commit(empty, [item(1)]), [item(1), item(2)]);
    expect(undo(two).items).toHaveLength(1);
    expect(redo(undo(two)).items).toHaveLength(2);
  });

  it("un cambio nuevo descarta lo rehacible", () => {
    const back = undo(commit(empty, [item(1)]));
    expect(commit(back, [item(2)]).future).toEqual([]);
  });

  it("un ajuste continuo es un solo paso", () => {
    const start = commit(empty, [item(1)]);
    const dragged = commit(commit(start, [item(1, { width: 5 })], "w1"), [item(1, { width: 9 })], "w1");
    expect(undo(dragged).items[0].width).toBe(4);
  });

  it("sin historia no cambia nada", () => {
    expect(undo(empty)).toBe(empty);
    expect(redo(empty)).toBe(empty);
  });
});

describe("selección", () => {
  it("elige el de arriba", () => {
    expect(hit([item(1), item(2)], [20, 20])?.id).toBe(2);
    expect(hit([item(1)], [200, 200])).toBeNull();
  });

  it("una flecha se elige por su trazo, no por su caja", () => {
    const arrow = item(1, { kind: "arrow", points: [[0, 0], [100, 100]] });
    expect(hit([arrow], [50, 52])?.id).toBe(1);
    expect(hit([arrow], [90, 10])).toBeNull();
  });

  it("mover no toca el original", () => {
    const original = item(1);
    expect(moved(original, 5, -5).points[0]).toEqual([15, 5]);
    expect(original.points[0]).toEqual([10, 10]);
  });

  it("los pasos siguen al mayor", () => {
    expect(nextStep([item(1, { kind: "step", step: 3 }), item(2)])).toBe(4);
    expect(nextStep([])).toBe(1);
  });
});
