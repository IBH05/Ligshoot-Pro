"""Atajos globales: se guardan como "modificadores:tecla" (códigos Win32)."""

from config import LEGACY_HOTKEYS, MOD_ALT, MOD_CONTROL, MOD_SHIFT, VK_SNAPSHOT

_NAMES = {
    VK_SNAPSHOT: "Impr Pant", 0x13: "Pausa", 0x20: "Espacio", 0x21: "Re Pág",
    0x22: "Av Pág", 0x23: "Fin", 0x24: "Inicio", 0x2D: "Insert",
}


def parse(value):
    """(modificadores, tecla) o None si está vacío o no es válido."""
    value = LEGACY_HOTKEYS.get(value, value)
    try:
        modifiers, key = (int(part) for part in value.split(":"))
    except ValueError:
        return None
    return (modifiers, key) if allowed(modifiers, key) else None


def allowed(modifiers, key):
    """Una letra suelta secuestraría el teclado: solo Impr Pant y F1-F24."""
    if not (0 < key < 256) or modifiers & ~(MOD_ALT | MOD_CONTROL | MOD_SHIFT):
        return False
    if key == VK_SNAPSHOT or 0x70 <= key <= 0x87:
        return True
    return bool(modifiers & (MOD_ALT | MOD_CONTROL))


def encode(modifiers, key):
    return f"{modifiers}:{key}"


def label(value):
    combo = parse(value)
    if combo is None:
        return "Sin atajo"
    modifiers, key = combo
    parts = [name for flag, name in ((MOD_CONTROL, "Ctrl"), (MOD_ALT, "Alt"),
                                     (MOD_SHIFT, "Shift")) if modifiers & flag]
    if key in _NAMES:
        name = _NAMES[key]
    elif 0x70 <= key <= 0x87:
        name = f"F{key - 0x6F}"
    elif chr(key).isascii() and chr(key).isalnum():
        name = chr(key)
    else:
        name = f"Tecla {key}"
    return " + ".join(parts + [name])
