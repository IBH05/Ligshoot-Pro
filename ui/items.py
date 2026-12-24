"""Anotaciones como objetos editables. Geometría en coordenadas de imagen."""

import copy
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPainterPathStroker,
    QPen, QPolygonF,
)
from PyQt6.QtWidgets import QGraphicsItem

from core import imaging
from ui.qt_utils import to_qimage

SEGMENTS = {"arrow", "line"}
BOXES = {"rect", "ellipse", "highlight", "redact", "blur", "pixelate"}
CENSORS = {"redact", "blur", "pixelate"}
STEP_RADIUS = 14


def contrast_color(color):
    c = QColor(color)
    luma = 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()
    return QColor("#111111" if luma > 165 else "#ffffff")


def text_font(size):
    font = QFont("Segoe UI")
    font.setPixelSize(max(6, int(size)))
    font.setWeight(QFont.Weight.DemiBold)
    return font


class Annotation(QGraphicsItem):
    """Un objeto dibujado sobre la captura.

    `data` contiene todo el estado (points, color, width, filled, text,
    number, font_size), así que deshacer es restaurar una copia.
    `source` devuelve (imagen_base, versión) para censurar sin destruirla.
    """

    def __init__(self, kind, data, source=None):
        super().__init__()
        self.kind = kind
        self.data = data
        self.source = source
        self._cache_key = None
        self._cache = None
        self.setZValue(1 if kind in CENSORS else 2)

    # -- estado --------------------------------------------------------
    def state(self):
        return copy.deepcopy(self.data)

    def set_state(self, state):
        self.prepareGeometryChange()
        self.data = copy.deepcopy(state)
        self.update()

    def update_data(self, **changes):
        self.prepareGeometryChange()
        self.data.update(changes)
        self.update()

    def translate(self, dx, dy):
        self.update_data(points=[(x + dx, y + dy) for x, y in self.data["points"]])

    def points(self):
        return [QPointF(*p) for p in self.data["points"]]

    def rect(self):
        pts = self.points()
        return QRectF(pts[0], pts[-1]).normalized()

    # -- tiradores -----------------------------------------------------
    def handles(self):
        if self.kind in SEGMENTS:
            return self.points()
        if self.kind in BOXES:
            r = self.rect()
            c = r.center()
            return [r.topLeft(), QPointF(c.x(), r.top()), r.topRight(),
                    QPointF(r.right(), c.y()), r.bottomRight(),
                    QPointF(c.x(), r.bottom()), r.bottomLeft(),
                    QPointF(r.left(), c.y())]
        return []

    def drag_handle(self, index, point):
        if self.kind in SEGMENTS:
            points = list(self.data["points"])
            points[index] = (point.x(), point.y())
        else:
            r = self.rect()
            left, top, right, bottom = r.left(), r.top(), r.right(), r.bottom()
            if index in (0, 6, 7):
                left = point.x()
            if index in (2, 3, 4):
                right = point.x()
            if index in (0, 1, 2):
                top = point.y()
            if index in (4, 5, 6):
                bottom = point.y()
            points = [(left, top), (right, bottom)]
        self.update_data(points=points)

    # -- geometría -----------------------------------------------------
    def _text_rect(self):
        metrics = QFontMetricsF(text_font(self.data["font_size"]))
        lines = self.data["text"].split("\n") or [""]
        width = max(metrics.horizontalAdvance(line) for line in lines)
        pad = self.data["font_size"] * 0.3
        return QRectF(QPointF(*self.data["points"][0]),
                      QPointF(self.data["points"][0][0] + width + 2 * pad,
                              self.data["points"][0][1]
                              + metrics.lineSpacing() * len(lines) + pad))

    def step_radius(self):
        return STEP_RADIUS + self.data["width"]

    def outline(self):
        """Rectángulo que ocupa el objeto (sin margen de pintado)."""
        if self.kind == "text":
            return self._text_rect()
        if self.kind == "step":
            x, y = self.data["points"][0]
            r = self.step_radius()
            return QRectF(x - r, y - r, 2 * r, 2 * r)
        if self.kind == "pen":
            return QPolygonF(self.points()).boundingRect()
        return self.rect()

    def boundingRect(self):  # noqa: N802
        margin = self.data["width"] * 6 + 20
        return self.outline().adjusted(-margin, -margin, margin, margin)

    def _path(self):
        path = QPainterPath()
        if self.kind in SEGMENTS or self.kind == "pen":
            pts = self.points()
            path.moveTo(pts[0])
            for p in pts[1:]:
                path.lineTo(p)
        elif self.kind == "ellipse":
            path.addEllipse(self.rect())
        else:
            path.addRect(self.outline())
        return path

    def shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(max(14.0, self.data["width"] + 8.0))
        path = self._path()
        hit = stroker.createStroke(path)
        hollow = self.kind in SEGMENTS or self.kind == "pen" or (
            self.kind in ("rect", "ellipse") and not self.data["filled"])
        if not hollow:
            hit.addPath(path)
        hit.setFillRule(Qt.FillRule.WindingFill)
        return hit

    # -- pintado -------------------------------------------------------
    def _censored(self):
        base, version = self.source()
        r = self.rect().toAlignedRect()
        x1, y1 = max(0, r.left()), max(0, r.top())
        x2 = min(base.shape[1], r.left() + r.width())
        y2 = min(base.shape[0], r.top() + r.height())
        if x2 - x1 < 2 or y2 - y1 < 2:
            return None, None
        key = (x1, y1, x2, y2, version, self.data["width"])
        if key != self._cache_key:
            effect = imaging.blur if self.kind == "blur" else imaging.pixelate
            self._cache = to_qimage(
                effect(base[y1:y2, x1:x2], self.data["width"] * 3))
            self._cache_key = key
        return QPointF(x1, y1), self._cache

    def paint(self, painter, option, widget=None):
        data = self.data
        color = QColor(data["color"])
        width = data["width"]
        pen = QPen(color, width, Qt.PenStyle.SolidLine,
                   Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if self.kind in ("blur", "pixelate"):
            origin, image = self._censored()
            if image is not None:
                painter.drawImage(origin, image)
        elif self.kind == "redact":
            painter.fillRect(self.rect(), color)
        elif self.kind == "highlight":
            painter.setCompositionMode(
                QPainter.CompositionMode.CompositionMode_Multiply)
            faded = QColor(color)
            faded.setAlpha(150)
            painter.fillRect(self.rect(), faded)
        elif self.kind in ("rect", "ellipse"):
            if data["filled"]:
                painter.setBrush(color)
            if self.kind == "rect":
                painter.drawRoundedRect(self.rect(), 3, 3)
            else:
                painter.drawEllipse(self.rect())
        elif self.kind in ("line", "pen"):
            painter.drawPath(self._path())
        elif self.kind == "arrow":
            self._paint_arrow(painter, color, width)
        elif self.kind == "step":
            r = self.step_radius()
            center = self.points()[0]
            painter.setPen(QPen(QColor("#ffffff"), 2))
            painter.setBrush(color)
            painter.drawEllipse(center, r, r)
            painter.setFont(text_font(r * 1.15))
            painter.setPen(contrast_color(color))
            painter.drawText(QRectF(center.x() - r, center.y() - r, 2 * r, 2 * r),
                             Qt.AlignmentFlag.AlignCenter, str(data["number"]))
        elif self.kind == "text":
            rect = self._text_rect()
            pad = data["font_size"] * 0.3
            if data["filled"]:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(color)
                painter.drawRoundedRect(rect, pad, pad)
                painter.setPen(contrast_color(color))
            else:
                painter.setPen(color)
            painter.setFont(text_font(data["font_size"]))
            painter.drawText(rect.adjusted(pad, pad / 2, pad, 0),
                             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                             data["text"])

    def _paint_arrow(self, painter, color, width):
        start, end = self.points()
        dx, dy = end.x() - start.x(), end.y() - start.y()
        length = math.hypot(dx, dy)
        if length < 1:
            return
        ux, uy = dx / length, dy / length
        head = min(length, 10 + width * 3.2)
        half = head * 0.55
        base = QPointF(end.x() - ux * head, end.y() - uy * head)
        painter.drawLine(start, QPointF(end.x() - ux * head * 0.7,
                                        end.y() - uy * head * 0.7))
        painter.setPen(QPen(color, 1))
        painter.setBrush(color)
        painter.drawPolygon(QPolygonF([
            end, QPointF(base.x() - uy * half, base.y() + ux * half),
            QPointF(base.x() + uy * half, base.y() - ux * half)]))
