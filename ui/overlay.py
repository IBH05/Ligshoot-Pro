"""
Screen Overlay Module
Full-virtual-desktop overlay used to select the capture area.
"""

from PyQt6.QtCore import QPoint, QRect, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QFont, QGuiApplication, QPainter, QPen,
)
from PyQt6.QtWidgets import QWidget

from config import (
    MAGNIFIER_SIZE,
    MAGNIFIER_ZOOM,
    MIN_SELECTION_SIZE,
    OVERLAY_DIM_ALPHA,
    SELECTION_COLOR,
)
from core.capture import capture
from ui.qt_utils import numpy_to_qpixmap


class CaptureOverlay(QWidget):
    """Borderless overlay covering every monitor.

    The screenshot is grabbed *before* showing, so the overlay itself is
    never part of the capture. The final crop is taken from that in-memory
    screenshot (no second grab).
    """

    selection_made = pyqtSignal(object)   # numpy BGR array
    cancelled = pyqtSignal()

    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)

        self._image, self._monitor = capture.capture_virtual_screen()
        self._pixmap = numpy_to_qpixmap(self._image)

        screens = QGuiApplication.screens()
        virtual = QRect()
        for screen in screens:
            virtual = virtual.united(screen.geometry())
        if virtual.isEmpty():
            virtual = QRect(
                self._monitor["left"], self._monitor["top"],
                self._monitor["width"], self._monitor["height"])
        self._virtual_rect = virtual
        self.setGeometry(virtual)

        self._start = None
        self._end = None
        self._cursor_pos = None
        self._selecting = False
        self._finished = False

    # ------------------------------------------------------------------
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def _scale(self):
        w = max(1, self.width())
        h = max(1, self.height())
        return self._image.shape[1] / w, self._image.shape[0] / h

    def _selection_rect(self):
        if self._start is None or self._end is None:
            return QRect()
        return QRect(self._start, self._end).normalized().intersected(self.rect())

    # ------------------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # 1. Screenshot, fitted to the whole virtual desktop.
        painter.drawPixmap(self.rect(), self._pixmap)

        # 2. Dim everything.
        painter.fillRect(self.rect(), QColor(0, 0, 0, OVERLAY_DIM_ALPHA))

        # 3. Redraw the selected area at full brightness.
        rect = self._selection_rect()
        sx, sy = self._scale()
        if not rect.isEmpty():
            source = QRectF(rect.left() * sx, rect.top() * sy,
                            rect.width() * sx, rect.height() * sy)
            painter.drawPixmap(QRectF(rect), self._pixmap, source)

            pen = QPen(QColor(SELECTION_COLOR), 2)
            painter.setPen(pen)
            painter.drawRect(rect.adjusted(0, 0, -1, -1))

            self._draw_size_badge(painter, rect, source)

        # 4. Help text when nothing is selected yet.
        if self._start is None:
            self._draw_hint(painter)

        # 5. Crosshair + magnifier following the cursor.
        if self._cursor_pos is not None and not rect.isEmpty():
            self._draw_magnifier(painter)

        painter.end()

    def _draw_hint(self, painter):
        text = "Arrastra para seleccionar  ·  Esc / clic derecho para cancelar"
        painter.setFont(QFont("Segoe UI", 11, QFont.Weight.DemiBold))
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + 36
        height = metrics.height() + 20
        x = (self.width() - width) // 2
        y = max(20, int(self.height() * 0.08))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(20, 20, 20, 210))
        painter.drawRoundedRect(QRect(x, y, width, height), 10, 10)
        painter.setPen(QColor(255, 255, 255))
        painter.drawText(QRect(x, y, width, height),
                         Qt.AlignmentFlag.AlignCenter, text)

    def _draw_size_badge(self, painter, rect, source):
        gx = int(round(self._monitor["left"] + source.left()))
        gy = int(round(self._monitor["top"] + source.top()))
        text = (f"{int(source.width())} × {int(source.height())}   "
                f"({gx}, {gy})")
        painter.setFont(QFont("Segoe UI", 9))
        metrics = painter.fontMetrics()
        width = metrics.horizontalAdvance(text) + 16
        height = metrics.height() + 8

        x = rect.left()
        y = rect.bottom() + 8
        if y + height > self.height():
            y = rect.top() - height - 8
        if y < 0:
            y = rect.top() + 8
        if x + width > self.width():
            x = self.width() - width - 4
        x = max(4, x)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(SELECTION_COLOR))
        painter.drawRoundedRect(QRect(x, y, width, height), 4, 4)
        painter.setPen(QColor(10, 30, 10))
        painter.drawText(QRect(x, y, width, height),
                         Qt.AlignmentFlag.AlignCenter, text)

    def _draw_magnifier(self, painter):
        rect = self._selection_rect()
        if rect.isEmpty():
            return
        sx, sy = self._scale()
        cursor = self._cursor_pos
        if not self.rect().contains(cursor):
            return

        box = MAGNIFIER_SIZE
        source_w = max(4.0, box * sx / MAGNIFIER_ZOOM)
        source_h = max(4.0, box * sy / MAGNIFIER_ZOOM)
        cx = cursor.x() * sx
        cy = cursor.y() * sy
        src = QRectF(cx - source_w / 2, cy - source_h / 2, source_w, source_h)
        # Clamp the source to the screenshot.
        src.moveLeft(max(0.0, min(src.left(), self._image.shape[1] - source_w)))
        src.moveTop(max(0.0, min(src.top(), self._image.shape[0] - source_h)))

        x = cursor.x() + 20
        y = cursor.y() + 20
        if x + box > self.width():
            x = cursor.x() - box - 20
        if y + box > self.height():
            y = cursor.y() - box - 20
        x, y = max(0, x), max(0, y)
        dest = QRectF(x, y, box, box)

        painter.setPen(QPen(QColor(0, 0, 0, 180), 3))
        painter.setBrush(QColor(0, 0, 0, 200))
        painter.drawRect(dest.adjusted(-2, -2, 2, 2))
        painter.drawPixmap(dest, self._pixmap, src)
        painter.setPen(QPen(QColor(SELECTION_COLOR), 2))
        painter.drawRect(dest)
        # Center pixel indicator.
        painter.setPen(QPen(QColor(255, 0, 0), 1))
        painter.drawLine(QPoint(int(dest.center().x()) - 4, int(dest.center().y())),
                         QPoint(int(dest.center().x()) + 4, int(dest.center().y())))
        painter.drawLine(QPoint(int(dest.center().x()), int(dest.center().y()) - 4),
                         QPoint(int(dest.center().x()), int(dest.center().y()) + 4))

    # ------------------------------------------------------------------
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self._cancel()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._start = event.position().toPoint()
            self._end = self._start
            self._cursor_pos = self._start
            self._selecting = True
            self.update()

    def mouseMoveEvent(self, event):  # noqa: N802
        self._cursor_pos = event.position().toPoint()
        if self._selecting:
            self._end = self._cursor_pos
        self.update()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or not self._selecting:
            return
        self._selecting = False
        self._end = event.position().toPoint()
        rect = self._selection_rect()
        if rect.width() < MIN_SELECTION_SIZE or rect.height() < MIN_SELECTION_SIZE:
            self._cancel()
            return

        sx, sy = self._scale()
        px1 = int(round(rect.left() * sx))
        py1 = int(round(rect.top() * sy))
        px2 = int(round(rect.right() * sx))
        py2 = int(round(rect.bottom() * sy))
        crop = capture.crop(self._image, px1, py1, px2, py2)
        if crop is None or crop.size == 0:
            self._cancel()
            return

        self._finished = True
        self.selection_made.emit(crop)
        self.close()

    # ------------------------------------------------------------------
    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._cancel()
            return
        super().keyPressEvent(event)

    def _cancel(self):
        if self._finished:
            return
        self._finished = True
        self.cancelled.emit()
        self.close()
