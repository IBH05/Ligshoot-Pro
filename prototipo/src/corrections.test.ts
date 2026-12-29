import { expect, test } from "vitest";
import { apply, applyAll, pieces, type Match } from "./corrections";

const match = (from: number, to: number, ...replacements: string[]): Match =>
  ({ from, to, replacements, message: "", spelling: false });

const text = "vamos a el cine manana";
const first = match(6, 10, "al");
const second = match(16, 22, "mañana", "manzana");

test("al cambiar una falta las siguientes se recolocan", () => {
  const next = apply(text, [first, second], first, "al");
  expect(next.text).toBe("vamos al cine manana");
  expect(next.matches).toHaveLength(1);
  expect(next.text.slice(next.matches[0].from, next.matches[0].to)).toBe("manana");
});

test("corregir todo ignora las que no tienen sugerencia o se pisan", () => {
  expect(applyAll(text, [first, second, match(8, 10, "él"), match(11, 15)])).toBe("vamos a él cine mañana");
});

test("los trozos reconstruyen el texto", () => {
  const found = pieces(text, [second, first]);
  expect(found.map((p) => p.text).join("")).toBe(text);
  expect(found.filter((p) => p.match).map((p) => p.text)).toEqual(["a el", "manana"]);
});

test("corregir todo no toca lo dudoso", () => {
  expect(applyAll(text, [{ ...first, sure: false }, second])).toBe("vamos a el cine mañana");
});
