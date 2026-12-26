import { describe, expect, it } from "vitest";
import {
  commit, empty, handles, hit, moved, nextStep, redo, resize, resizeBox, snapCrop, undo, type Item,
} from "./model";

const item = (id: number, extra: Partial<Item> = {}): Item => ({
  id, kind: "rect", points: [[10, 10], [50, 40]], color: "#000", width: 4, ...extra,
});

describe("historial", () => {
  it("deshace y rehace", () => {
    const two = commit(commit(empty, { items: [item(1)] }), { items: [item(1), item(2)] });
    expect(undo(two).doc.items).toHaveLength(1);
    expect(redo(undo(two)).doc.items).toHaveLength(2);
  });

  it("un cambio nuevo descarta lo rehacible", () => {
    const back = undo(commit(empty, { items: [item(1)] }));
    expect(commit(back, { items: [item(2)] }).future).toEqual([]);
  });

  it("un ajuste continuo es un solo paso", () => {
    const start = commit(empty, { items: [item(1)] });
    const dragged = commit(commit(start, { items: [item(1, { width: 5 })] }, "w1"), { items: [item(1, { width: 9 })] }, "w1");
    expect(undo(dragged).doc.items[0].width).toBe(4);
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

describe("tamaño", () => {
  const box = { x: 10, y: 10, width: 40, height: 30 };

  it("una esquina mueve dos bordes y puede cruzar al otro lado", () => {
    expect(resizeBox(box, 4, [100, 90])).toEqual({ x: 10, y: 10, width: 90, height: 80 });
    expect(resizeBox(box, 4, [0, 0])).toEqual({ x: 0, y: 0, width: 10, height: 10 });
  });

  it("un tirador lateral solo mueve su borde", () => {
    expect(resizeBox(box, 3, [70, 999])).toEqual({ x: 10, y: 10, width: 60, height: 30 });
  });

  it("la flecha mueve sus puntas; el texto y los pasos no tienen tiradores", () => {
    const arrow = item(1, { kind: "arrow" });
    expect(resize(arrow, 1, [99, 98]).points).toEqual([[10, 10], [99, 98]]);
    expect(handles(item(1, { kind: "step" }))).toEqual([]);
    expect(handles(item(1, { kind: "text", text: "a" }))).toEqual([]);
  });

  it("un trazo se estira entero", () => {
    const pen = item(1, { kind: "pen", points: [[0, 0], [10, 20], [20, 10]] });
    expect(resize(pen, 4, [40, 40]).points).toEqual([[0, 0], [20, 40], [40, 20]]);
  });
});

describe("recorte", () => {
  const area = { x: 0, y: 0, width: 100, height: 80 };

  it("se ajusta a píxeles enteros dentro de la imagen", () => {
    expect(snapCrop({ x: -5, y: 2.4, width: 50.2, height: 500 }, area))
      .toEqual({ x: 0, y: 2, width: 45, height: 78 });
  });

  it("demasiado pequeño no recorta", () => {
    expect(snapCrop({ x: 10, y: 10, width: 5, height: 40 }, area)).toBeNull();
  });
});
