import { describe, expect, it } from "vitest";
import { hotkeyText, type Press } from "./hotkey";

const press = (code: string, extra: Partial<Press> = {}): Press => ({
  code, ctrlKey: false, altKey: false, shiftKey: false, metaKey: false, ...extra,
});

describe("atajo pulsado", () => {
  it("nombra modificadores y tecla", () => {
    expect(hotkeyText(press("KeyK", { ctrlKey: true, altKey: true }))).toBe("Ctrl+Alt+K");
    expect(hotkeyText(press("Digit4", { metaKey: true, shiftKey: true }))).toBe("Shift+Super+4");
    expect(hotkeyText(press("PrintScreen"))).toBe("PrintScreen");
  });

  it("espera a que haya una tecla de verdad", () => {
    expect(hotkeyText(press("ControlLeft", { ctrlKey: true }))).toBeNull();
    expect(hotkeyText(press("Escape"))).toBeNull();
  });
});
