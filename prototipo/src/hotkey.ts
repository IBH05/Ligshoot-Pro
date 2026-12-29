/** Del teclado del navegador al texto de atajo que entiende la app. */
export interface Press {
  code: string;
  ctrlKey: boolean;
  altKey: boolean;
  shiftKey: boolean;
  metaKey: boolean;
}

function keyName(code: string): string | null {
  const simple = /^(?:Key([A-Z])|Digit(\d))$/.exec(code);
  if (simple) return simple[1] ?? simple[2];
  return /^(F\d{1,2}|PrintScreen|Space|Insert|Delete|Home|End|PageUp|PageDown|Arrow(Up|Down|Left|Right)|Numpad\d)$/.test(code)
    ? code
    : null;
}

/** `null` mientras solo haya modificadores (o una tecla que no sirve). */
export function hotkeyText(press: Press): string | null {
  const key = keyName(press.code);
  if (!key) return null;
  const modifiers = [
    press.ctrlKey && "Ctrl",
    press.altKey && "Alt",
    press.shiftKey && "Shift",
    press.metaKey && "Super",
  ].filter(Boolean);
  return [...modifiers, key].join("+");
}
