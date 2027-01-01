import { expect, test, vi } from "vitest";

vi.mock("@tauri-apps/api/window", () => ({ getCurrentWindow: () => ({}) }));
vi.stubGlobal("matchMedia", () => ({ matches: false }));
const { parseLook } = await import("./look");

test("sin nada guardado sigue a Windows", () => {
  expect(parseLook(null)).toEqual({ theme: "system", glass: 20 });
});

test("recupera lo elegido y descarta lo que no vale", () => {
  expect(parseLook('{"theme":"light","glass":0}')).toEqual({ theme: "light", glass: 0 });
  expect(parseLook('{"theme":"rosa","glass":900}')).toEqual({ theme: "system", glass: 100 });
  expect(parseLook("{roto")).toEqual({ theme: "system", glass: 20 });
});
