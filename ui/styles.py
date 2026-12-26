"""Estilo propio de cada herramienta: color, grosor, tamaño de letra y relleno."""

from PyQt6.QtGui import QColor

# Herramientas que dibujan con "el color" y se actualizan al usar el cuentagotas.
DRAWING_TOOLS = ("arrow", "line", "rect", "ellipse", "pen", "text", "step")
_DEFAULT_COLORS = {"highlight": "#ffcc00", "redact": "#111111"}


def style_for(settings, tool):
    stored = settings.get("tool_styles").get(tool)
    stored = stored if isinstance(stored, dict) else {}
    style = {
        "color": _DEFAULT_COLORS.get(tool, settings.get("color")),
        "width": settings.get("stroke"),
        "font_size": settings.get("font_size"),
        "filled": False,
    }
    for key, value in style.items():
        candidate = stored.get(key)
        if type(candidate) is type(value):
            style[key] = candidate
    if not QColor(style["color"]).isValid():
        style["color"] = settings.get("color")
    return style


def remember(settings, tools, **changes):
    profiles = dict(settings.get("tool_styles"))
    for tool in tools:
        previous = profiles.get(tool)
        profiles[tool] = {**(previous if isinstance(previous, dict) else {}),
                          **changes}
    settings.set("tool_styles", profiles)
