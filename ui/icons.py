"""Iconos de línea propios (SVG en memoria) teñidos según el tema."""

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from ui.theme import theme

_PATHS = {
    "select": '<path d="M5 3l14 8-6 1.5L10 19z"/>',
    "arrow": '<path d="M5 19L19 5M9 5h10v10"/>',
    "line": '<path d="M5 19L19 5"/>',
    "rect": '<rect x="4" y="5" width="16" height="14" rx="2"/>',
    "ellipse": '<ellipse cx="12" cy="12" rx="9" ry="7"/>',
    "pen": '<path d="M4 20l1-4L16 5l3 3L8 19zM14 7l3 3"/>',
    "highlight": '<path d="M9 14l-3 3 2 2h3l2-2M9 14l7-9 4 4-7 8zM4 22h16"/>',
    "text": '<path d="M5 7V5h14v2M12 5v14M9 19h6"/>',
    "step": '<circle cx="12" cy="12" r="9"/><path d="M10 9.5L12.5 8v8"/>',
    "blur": '<path d="M12 3c3.5 4.5 6 7.7 6 11a6 6 0 0 1-12 0c0-3.3 2.5-6.500 6-11z"/>',
    "pixelate": '<path d="M4 4h5v5H4zM15 4h5v5h-5zM9.5 9.5h5v5h-5zM4 15h5v5H4zM15 15h5v5h-5z"/>',
    "redact": '<rect x="3" y="8" width="18" height="8" rx="1" fill="currentColor"/>',
    "erase": '<path d="M8 20l-5-5L14 4l7 7-9 9zM8 10l7 7M12 20h9"/>',
    "crop": '<path d="M7 2v15h15M2 7h15v15"/>',
    "eyedropper": '<path d="M13 8l3 3-8 8-4 1 1-4zM12 6l6 6M15 8l3-3a2 2 0 0 0-3-3l-3 3"/>',
    "undo": '<path d="M9 7L4 12l5 5M4 12h10a6 6 0 0 1 6 6"/>',
    "redo": '<path d="M15 7l5 5-5 5M20 12H10a6 6 0 0 0-6 6"/>',
    "copy": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4V4h11v1"/>',
    "save": '<path d="M5 3h11l4 4v14H4V3zM8 3v6h7V3M7 21v-7h10v7"/>',
    "export": '<path d="M12 15V3M7 8l5-5 5 5M4 14v7h16v-7"/>',
    "pin": '<path d="M9 3h6l-1 7 4 4H6l4-4zM12 14v8"/>',
    "scan": '<path d="M3 8V4h5M16 3h5v5M21 16v5h-5M8 21H3v-5M7 12h10M7 8h10M7 16h6"/>',
    "lens": '<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5"/>',
    "wand": '<path d="M4 20L15 9M17 3v4M15 5h4M20 11v3M18.5 12.5h3M8 4v3M6.500 5.500h3"/>',
    "zoom_in": '<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5M8 11h6M11 8v6"/>',
    "zoom_out": '<circle cx="11" cy="11" r="7"/><path d="M16 16l5 5M8 11h6"/>',
    "fit": '<path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/>',
    "camera": '<path d="M3 8h4l2-3h6l2 3h4v12H3z"/><circle cx="12" cy="13.500" r="3.500"/>',
    "screen": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M9 20h6M12 16v4"/>',
    "timer": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/>',
    "home": '<path d="M3 11l9-8 9 8M5 10v10h14V10"/>',
    "library": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 16l5-5 5 5 3-3 5 5"/><circle cx="15.500" cy="9" r="1.500"/>',
    "settings": '<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
    "folder": '<path d="M3 6h6l2 3h10v11H3z"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14"/>',
    "open": '<path d="M14 4h6v6M20 4l-9 9M18 14v6H4V6h6"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "check": '<path d="M4 12l5 5L20 6"/>',
}


def pixmap(name, color=None, size=20, scale=2.0):
    color = color or theme.color("text").name()
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" color="{color}" stroke-width="1.8" '
           f'stroke-linecap="round" stroke-linejoin="round">{_PATHS[name]}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    image = QPixmap(int(size * scale), int(size * scale))
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    renderer.render(painter, QRectF(0, 0, image.width(), image.height()))
    painter.end()
    image.setDevicePixelRatio(scale)
    return image


def icon(name, color=None):
    return QIcon(pixmap(name, color))


def app_icon():
    """Icono de la aplicación: visor sobre fondo azul."""
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
           '<rect x="2" y="2" width="60" height="60" rx="15" fill="#3d6df2"/>'
           '<path d="M16 26V16h10M38 16h10v10M48 38v10H38M26 48H16V38" fill="none" '
           'stroke="#fff" stroke-width="5" stroke-linecap="round" '
           'stroke-linejoin="round"/><circle cx="32" cy="32" r="7" fill="#fff"/></svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    result = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        image = QPixmap(size, size)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        renderer.render(painter)
        painter.end()
        result.addPixmap(image)
    return result
