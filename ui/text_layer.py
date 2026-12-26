"""Texto seleccionable sobre la imagen: líneas, posiciones y selección.

Coordenadas en píxeles de la imagen. Una posición es (línea, columna).
"""

from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QFont, QFontMetricsF

from core import image_translation


def _inside(box, area):
    x, y, w, h = box
    ax, ay, aw, ah = area
    return ax <= x + w / 2 <= ax + aw and ay <= y + h / 2 <= ay + ah


class Line:
    """Una línea y la x de cada frontera entre caracteres."""

    def __init__(self, words):
        font = QFont("Segoe UI")
        font.setPixelSize(100)
        metrics = QFontMetricsF(font)
        self.text, self.xs = "", []
        for word, (x, _y, w, _h) in words:
            if self.text:
                self.text += " "
            self.xs.append(x)       # donde empieza esta palabra
            # El ancho de cada letra se reparte según una fuente corriente.
            total = metrics.horizontalAdvance(word) or 1.0
            self.text += word
            self.xs += [x + w * metrics.horizontalAdvance(word[:i]) / total
                        for i in range(1, len(word) + 1)]
        left = min(b[0] for _, b in words)
        top = min(b[1] for _, b in words)
        right = max(b[0] + b[2] for _, b in words)
        bottom = max(b[1] + b[3] for _, b in words)
        self.rect = QRectF(left, top, right - left, bottom - top)

    def column(self, x):
        return min(range(len(self.xs)), key=lambda i: abs(self.xs[i] - x))

    def span(self, start, end):
        left, right = self.xs[start], self.xs[end]
        return QRectF(left, self.rect.top(), right - left, self.rect.height())


class TextLayer:
    def __init__(self, segments, words):
        """`segments` y `words` son [(texto, (x, y, w, h))] como los da el OCR."""
        self.segments, self.words = list(segments), list(words)
        self.lines = []
        pending = list(words)
        # Los párrafos van seguidos: arrastrar por una columna no salta a otra.
        for block in image_translation.group_blocks(self.segments):
            for text, box in block.lines:
                mine = sorted((w for w in pending if _inside(w[1], box)),
                              key=lambda w: w[1][0])
                for word in mine:
                    pending.remove(word)
                self.lines.append(Line(mine or [(text, box)]))

    def without(self, areas):
        """Copia sin lo que quede debajo de `areas` (lo censurado)."""
        if not areas:
            return self

        def visible(items):
            return [(t, b) for t, b in items
                    if not any(QRectF(*b).intersects(a) for a in areas)]

        words = visible(self.words)
        segments = []
        for text, box in self.segments:
            if visible([(text, box)]):
                segments.append((text, box))
                continue
            # Tapada en parte: quedan solo las palabras que se ven.
            left = sorted((w for w in words if _inside(w[1], box)),
                          key=lambda w: w[1][0])
            if left:
                x = left[0][1][0]
                right = max(w[1][0] + w[1][2] for w in left)
                segments.append((" ".join(t for t, _ in left),
                                 (x, box[1], right - x, box[3])))
        return TextLayer(segments, words)

    # -- posiciones ----------------------------------------------------
    def position(self, point):
        """La posición más cercana al punto, o None si no hay texto."""
        def distance(index):
            r = self.lines[index].rect
            dx = max(r.left() - point.x(), 0, point.x() - r.right())
            dy = max(r.top() - point.y(), 0, point.y() - r.bottom())
            return dy * 4 + dx

        if not self.lines:
            return None
        line = min(range(len(self.lines)), key=distance)
        return line, self.lines[line].column(point.x())

    def word_at(self, position):
        line, column = position
        text = self.lines[line].text
        start = text.rfind(" ", 0, column) + 1
        end = text.find(" ", column)
        return (line, start), (line, len(text) if end < 0 else end)

    def line_at(self, position):
        line = position[0]
        return (line, 0), (line, len(self.lines[line].text))

    def everything(self):
        if not self.lines:
            return None
        return (0, 0), (len(self.lines) - 1, len(self.lines[-1].text))

    # -- selección -----------------------------------------------------
    def _spans(self, selection):
        (first, start), (last, end) = sorted(selection)
        for index in range(first, last + 1):
            yield (self.lines[index], start if index == first else 0,
                   end if index == last else len(self.lines[index].text))

    def text(self, selection):
        if selection is None:
            return ""
        return "\n".join(line.text[a:b] for line, a, b in self._spans(selection))

    def rects(self, selection):
        if selection is None:
            return []
        return [line.span(a, b) for line, a, b in self._spans(selection) if b > a]
