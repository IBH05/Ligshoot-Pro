"""Selección de captura: un overlay por monitor con una selección compartida.

Todas las coordenadas de la sesión son píxeles físicos relativos a la imagen
del escritorio virtual, de modo que las escalas DPI mezcladas no desplazan nada.
"""

from PyQt6.QtCore import QObject, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor, QCursor, QFont, QGuiApplication, QPainter, QPen, QPixmap,
)
from PyQt6.QtWidgets import QLabel, QWidget

from core import capture
from ui.qt_utils import to_qimage
from utils import win32

ACCENT = QColor("#5b8cff")
CLICK_SLOP = 4
LOUPE_PIXELS = 15
LOUPE_SIZE = 135


class CaptureSession(QObject):
    captured = pyqtSignal(object)   # ndarray BGR
    cancelled = pyqtSignal()

    def __init__(self, image=None, origin=(0, 0), monitors=None, windows=None):
        super().__init__()
        if image is None:
            windows = win32.window_rects()
            image, origin = capture.grab_desktop()
            monitors = win32.monitor_rects()
        self.image = image
        self.pixmap = QPixmap.fromImage(to_qimage(image))
        ox, oy = origin
        height, width = image.shape[:2]
        desktop = QRect(0, 0, width, height)

        def local(rect):
            left, top, right, bottom = rect
            return QRect(left - ox, top - oy, right - left, bottom - top) & desktop

        self.origin = origin
        self.monitors = [local(m) for m in monitors or []] or [desktop]
        self.windows = [r for r in map(local, windows or []) if not r.isEmpty()]
        self.start = None
        self.cursor = QPointF(-1, -1).toPoint()
        self.overlays = []
        self._done = False

    # -- ventanas ------------------------------------------------------
    def show(self):
        screens = QGuiApplication.screens()
        for index, monitor in enumerate(self.monitors):
            # Qt 6 conserva el origen nativo de cada pantalla.
            top_left = (monitor.x() + self.origin[0], monitor.y() + self.origin[1])
            screen = next(
                (s for s in screens
                 if (s.geometry().x(), s.geometry().y()) == top_left),
                screens[min(index, len(screens) - 1)])
            overlay = OverlayWindow(self, monitor, screen)
            self.overlays.append(overlay)
            overlay.show()
        x, y = win32.cursor_position()
        self.move((x - self.origin[0], y - self.origin[1]))
        for overlay in self.overlays:
            if overlay.monitor.contains(self.cursor):
                overlay.activateWindow()
                overlay.setFocus()

    def _update(self):
        for overlay in self.overlays:
            overlay.update()

    def _finish(self):
        self._done = True
        for overlay in self.overlays:
            overlay.hide()
            overlay.deleteLater()
        self.overlays = []

    # -- selección -----------------------------------------------------
    def monitor_at(self, point):
        return next((m for m in self.monitors if m.contains(point)), self.monitors[0])

    def hovered_rect(self):
        return next((w for w in self.windows if w.contains(self.cursor)),
                    self.monitor_at(self.cursor))

    def dragging(self):
        return (self.start is not None
                and (self.cursor - self.start).manhattanLength() > CLICK_SLOP)

    def selection(self):
        if not self.dragging():
            return self.hovered_rect()
        left, right = sorted((self.start.x(), self.cursor.x()))
        top, bottom = sorted((self.start.y(), self.cursor.y()))
        return QRect(left, top, right - left + 1, bottom - top + 1) & QRect(
            0, 0, self.image.shape[1], self.image.shape[0])

    def move(self, point):
        self.cursor.setX(int(point[0]))
        self.cursor.setY(int(point[1]))
        self._update()

    def press(self, point):
        self.move(point)
        self.start = QPointF(*point).toPoint()

    def release(self, point):
        if self.start is None:
            return
        self.move(point)
        self.take(self.selection())

    def take(self, rect):
        if self._done:
            return
        result = capture.crop(self.image, rect.x(), rect.y(),
                              rect.x() + rect.width(), rect.y() + rect.height())
        if result is None:
            self.cancel()
            return
        self._finish()
        self.captured.emit(result)

    def cancel(self):
        if not self._done:
            self._finish()
            self.cancelled.emit()

    def color_at_cursor(self):
        x, y = self.cursor.x(), self.cursor.y()
        if not (0 <= x < self.image.shape[1] and 0 <= y < self.image.shape[0]):
            return "#000000"
        b, g, r = (int(v) for v in self.image[y, x])
        return f"#{r:02x}{g:02x}{b:02x}"


class OverlayWindow(QWidget):
    def __init__(self, session, monitor, screen):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.session = session
        self.monitor = monitor
        self.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def _physical(self):
        x, y = win32.cursor_position()
        return (x - self.session.origin[0], y - self.session.origin[1])

    def _to_local(self, rect):
        sx = self.width() / self.monitor.width()
        sy = self.height() / self.monitor.height()
        return QRectF((rect.x() - self.monitor.x()) * sx,
                      (rect.y() - self.monitor.y()) * sy,
                      rect.width() * sx, rect.height() * sy)

    # -- eventos -------------------------------------------------------
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            self.session.cancel()
        elif event.button() == Qt.MouseButton.LeftButton:
            self.session.press(self._physical())

    def mouseMoveEvent(self, event):  # noqa: N802
        self.session.move(self._physical())

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.session.release(self._physical())

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        session = self.session
        if key == Qt.Key.Key_Escape:
            session.cancel()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            session.take(session.monitor_at(session.cursor))
        elif key == Qt.Key.Key_A:
            session.take(QRect(0, 0, session.image.shape[1], session.image.shape[0]))
        elif key == Qt.Key.Key_C:
            QGuiApplication.clipboard().setText(session.color_at_cursor())
            session.cancel()
        else:
            steps = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                     Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
            if key in steps:
                dx, dy = steps[key]
                QCursor.setPos(QCursor.pos().x() + dx, QCursor.pos().y() + dy)
                session.move(self._physical())

    def closeEvent(self, event):  # noqa: N802
        self.session.cancel()
        super().closeEvent(event)

    # -- pintado -------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802
        session = self.session
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        full = QRectF(self.rect())
        painter.drawPixmap(full, session.pixmap, QRectF(self.monitor))
        painter.fillRect(full, QColor(6, 8, 14, 125))

        selection = session.selection()
        visible = selection & self.monitor
        if not visible.isEmpty():
            target = self._to_local(visible)
            painter.drawPixmap(target, session.pixmap, QRectF(visible))
            painter.setPen(QPen(ACCENT, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self._to_local(selection).adjusted(1, 1, -1, -1))

        if self.monitor.contains(session.cursor):
            self._draw_size(painter, selection)
            self._draw_loupe(painter)
        if session.start is None:
            self._draw_hint(painter)

    def _pill(self, painter, x, y, text):
        painter.setFont(QFont("Segoe UI", 9))
        metrics = painter.fontMetrics()
        rect = QRectF(x, y, metrics.horizontalAdvance(text) + 20,
                      metrics.height() + 10)
        rect.moveLeft(max(6.0, min(rect.left(), self.width() - rect.width() - 6)))
        rect.moveTop(max(6.0, min(rect.top(), self.height() - rect.height() - 6)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(20, 22, 28, 235))
        painter.drawRoundedRect(rect, 7, 7)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def _draw_size(self, painter, selection):
        local = self._to_local(selection)
        y = local.top() - 32 if local.top() > 40 else local.top() + 8
        self._pill(painter, local.left(), y,
                   f"{selection.width()} × {selection.height()}")

    def _draw_hint(self, painter):
        text = ("Arrastra para una región  ·  Clic para la ventana  ·  "
                "Enter pantalla  ·  A todo  ·  C copiar color  ·  Esc salir")
        painter.setFont(QFont("Segoe UI", 9))
        width = painter.fontMetrics().horizontalAdvance(text) + 20
        self._pill(painter, (self.width() - width) / 2, 22, text)

    def _draw_loupe(self, painter):
        session = self.session
        local = self._to_local(QRect(session.cursor, session.cursor))
        x, y = local.x() + 22, local.y() + 22
        if x + LOUPE_SIZE > self.width():
            x = local.x() - LOUPE_SIZE - 22
        if y + LOUPE_SIZE + 34 > self.height():
            y = local.y() - LOUPE_SIZE - 56
        box = QRectF(x, y, LOUPE_SIZE, LOUPE_SIZE)
        half = LOUPE_PIXELS // 2
        source = QRectF(session.cursor.x() - half, session.cursor.y() - half,
                        LOUPE_PIXELS, LOUPE_PIXELS)
        painter.fillRect(box, QColor("#000000"))
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        painter.drawPixmap(box, session.pixmap, source)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        cell = LOUPE_SIZE / LOUPE_PIXELS
        painter.setPen(QPen(ACCENT, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(QRectF(x + half * cell, y + half * cell, cell, cell))
        painter.setPen(QPen(QColor(255, 255, 255, 200), 1))
        painter.drawRect(box)
        self._pill(painter, x, y + LOUPE_SIZE + 6,
                   f"{session.color_at_cursor()}   "
                   f"{session.cursor.x()}, {session.cursor.y()}")


class Countdown(QLabel):
    """Cuenta atrás flotante que no roba el foco (para menús desplegados)."""

    finished = pyqtSignal()

    def __init__(self, seconds):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool
                         | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background: #1d2027; color: white; font-size: 34px;"
                           " font-weight: 600; border: 2px solid #5b8cff;")
        self.setFixedSize(92, 92)
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - 120, screen.bottom() - 120)
        self._left = seconds
        self.setText(str(seconds))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

    def _tick(self):
        self._left -= 1
        if self._left > 0:
            self.setText(str(self._left))
            return
        self._timer.stop()
        self.hide()
        QTimer.singleShot(150, self.finished.emit)
