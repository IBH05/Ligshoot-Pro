"""Escribe la traducción donde estaba el texto original."""

import numpy as np
from PyQt6.QtCore import QRect, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter

from core import image_translation
from ui.qt_utils import to_array, to_qimage

MIN_FONT = 8
REFERENCE = 100         # tamaño al que se miden las proporciones de la letra


def _font(size, bold=False):
    font = QFont("Segoe UI")
    font.setPixelSize(max(1, int(round(size))))
    font.setBold(bold)
    return font


def _coverage(text, size, bold):
    """Píxeles de tinta al escribir `text`: sirve para reconocer la negrita."""
    metrics = QFontMetrics(_font(size, bold))
    image = QImage(metrics.horizontalAdvance(text) + 8, metrics.height() + 8,
                   QImage.Format.Format_Grayscale8)
    image.fill(0)
    painter = QPainter(image)
    painter.setFont(_font(size, bold))
    painter.setPen(QColor("#ffffff"))
    painter.drawText(4, 4 + metrics.ascent(), text)
    painter.end()
    buffer = image.constBits()
    buffer.setsize(image.sizeInBytes())
    return int((np.frombuffer(buffer, np.uint8) >= 128).sum())


def _original_style(block):
    """(tamaño, negrita) de la letra original, según sus trazos."""
    sizes, votes = [], []
    for (text, box), ink in zip(block.lines, block.ink):
        tight = QFontMetrics(_font(REFERENCE)).tightBoundingRect(text)
        size = (ink[3] * REFERENCE / tight.height() if tight.height() else box[3] * 0.7)
        if len(text) >= 8 and tight.width():    # en líneas largas, el ancho afina
            by_width = ink[2] * REFERENCE / tight.width()
            size = (size + max(0.85 * size, min(by_width, 1.15 * size))) / 2
        size = max(MIN_FONT, min(size, box[3]))
        sizes.append(size)
        regular = _coverage(text, size, False)
        bold = _coverage(text, size, True)
        votes.append(ink[4] > (regular + bold) / 2)
    return float(np.median(sizes)), sum(votes) * 2 > len(votes)


def _free_space(image, box, background, limit):
    """Píxeles libres (del color del fondo) a la derecha del bloque."""
    x, y, w, h = (int(v) for v in box)
    start = min(image.shape[1], x + w + max(2, int(h * 0.12)))
    strip = image[max(0, y):y + h, start:start + limit].astype(np.int16)
    if not strip.size:
        return 0
    busy = np.nonzero((np.abs(strip - background).max(axis=2) > 25).any(axis=0))[0]
    free = int(busy[0]) if busy.size else strip.shape[1]
    return max(0, free - 4)


def _fit(text, width, height, size, bold, single_line):
    """(fuente, partir en renglones) con la mayor letra que cabe."""
    size = int(round(size))
    if single_line:     # mejor encoger un poco que partir en dos renglones
        for candidate in range(size, max(MIN_FONT, int(size * 0.75)) - 1, -1):
            font = _font(candidate, bold)
            if QFontMetrics(font).horizontalAdvance(text) <= width:
                return font, False
    flags = int(Qt.TextFlag.TextWordWrap)
    candidate = size
    while candidate > MIN_FONT:
        bounds = QFontMetrics(_font(candidate, bold)).boundingRect(
            QRect(0, 0, int(width), 10_000), flags, text)
        if bounds.height() <= height and bounds.width() <= width:
            break
        candidate -= 1
    return _font(candidate, bold), True


def _wrap(text, metrics, width):
    lines = []
    for word in text.split():
        if lines and metrics.horizontalAdvance(f"{lines[-1]} {word}") <= width:
            lines[-1] += f" {word}"
        else:
            lines.append(word)
    return lines


def _record(placed, line, left, baseline, metrics):
    """Apunta la caja de la línea y de cada palabra para poder seleccionarlas."""
    segments, words = placed
    top, height = baseline - metrics.ascent(), metrics.height()
    segments.append((line, (left, top, metrics.horizontalAdvance(line), height)))
    start = 0
    for word in line.split(" "):
        words.append((word, (left + metrics.horizontalAdvance(line[:start]), top,
                             metrics.horizontalAdvance(word), height)))
        start += len(word) + 1


def render(base, blocks, placed=None):
    """Nueva imagen BGR con los bloques traducidos en su sitio.

    `placed` = ([], []) recibe las líneas y palabras escritas, con sus cajas.
    """
    clean = image_translation.erase(base, blocks)
    canvas = to_qimage(clean)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    for block in blocks:
        x, y, w, h = block.box
        background, foreground, flat = block.colors[0]
        size, bold = _original_style(block)
        single = len(block.lines) == 1
        left = min(ink[0] for ink in block.ink)
        # Un párrafo conserva su ancho; una línea suelta puede usar el hueco libre.
        extra = (_free_space(clean, block.box, background, int(max(w, 4 * h)))
                 if single else 0)
        width = x + w + extra - left
        font, wrap = _fit(block.translation, width, h * 1.2, size, bold, single)
        painter.setFont(font)
        blue, green, red = foreground
        painter.setPen(QColor(red, green, blue))

        # Se alinea por la línea base del original, no por la caja del OCR.
        metrics = QFontMetrics(font)
        first_text, _ = block.lines[0]
        original = QFontMetrics(_font(size, bold)).tightBoundingRect(first_text)
        baseline = block.ink[0][1] - original.top()
        lines = (_wrap(block.translation, metrics, width + 2) if wrap
                 else [block.translation])
        for index, line in enumerate(lines):
            y_line = int(baseline) + index * metrics.lineSpacing()
            painter.drawText(left, y_line, line)
            if placed is not None:
                _record(placed, line, left, y_line, metrics)
    painter.end()
    return to_array(canvas)
