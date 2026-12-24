"""
Image Canvas Widget
===================
Professional image viewer with zoom, pan and image-space mouse signals.

The canvas is based on ``QGraphicsView`` instead of a plain ``QWidget`` so
scrolling, zooming and coordinate mapping are handled natively.  The public
signal API is deliberately kept compatible with the previous canvas:
``mouse_pressed`` / ``mouse_moved`` / ``mouse_released`` emit ``QPoint`` in
image coordinates.
"""

from PyQt6.QtCore import QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QGraphicsPixmapItem, QGraphicsScene, QGraphicsView,
)

from config import ZOOM_DEFAULT, ZOOM_FIT_PADDING, ZOOM_MAX, ZOOM_MIN, ZOOM_STEP
from ui.qt_utils import numpy_to_qimage


class ImageCanvas(QGraphicsView):
    """Zoomable/pannable image viewer with image-space mouse signals."""

    mouse_pressed = pyqtSignal(QPoint)
    mouse_moved = pyqtSignal(QPoint)
    mouse_released = pyqtSignal(QPoint)
    zoom_changed = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)

        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._pixmap_item = QGraphicsPixmapItem()
        self._pixmap_item.setTransformationMode(
            Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)

        self._zoom_level = ZOOM_DEFAULT
        self._cursor = Qt.CursorShape.CrossCursor
        self._drawing = False
        self._panning = False
        self._pan_start = None
        self._space_pressed = False
        self._has_image = False

        self.setRenderHints(
            QPainter.RenderHint.Antialiasing
            | QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setBackgroundBrush(QColor("#1e272e"))
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(self._cursor)
        self.setMinimumSize(320, 240)

    # ------------------------------------------------------------------
    # Image management
    # ------------------------------------------------------------------
    def set_image(self, image):
        """Set a numpy (BGR/BGRA/gray), QImage or QPixmap image."""
        if isinstance(image, QPixmap):
            pixmap = image
        elif isinstance(image, QImage):
            pixmap = QPixmap.fromImage(image)
        elif image is not None:
            pixmap = QPixmap.fromImage(numpy_to_qimage(image))
        else:
            pixmap = QPixmap()

        if pixmap.isNull():
            self._pixmap_item.setPixmap(QPixmap())
            self._scene.setSceneRect(QRectF())
            self._has_image = False
            self._zoom_level = ZOOM_DEFAULT
            self.update()
            return

        old_size = self._image_size()
        self._pixmap_item.setPixmap(pixmap)
        self._scene.setSceneRect(QRectF(pixmap.rect()))
        self._has_image = True
        new_size = (pixmap.width(), pixmap.height())
        if not old_size or old_size != new_size:
            self.fit_to_window()
        else:
            self.viewport().update()

    def display_image(self, image):
        """Display an image, fitting it to the window when it changes size."""
        self.set_image(image)

    def refresh_image(self, image):
        """Refresh the image, preserving zoom unless the dimensions changed."""
        self.set_image(image)

    def image(self):
        """Return the current image as a QImage (may be null)."""
        pixmap = self._pixmap_item.pixmap()
        if pixmap.isNull():
            return QImage()
        return pixmap.toImage()

    def _image_size(self):
        pixmap = self._pixmap_item.pixmap()
        if pixmap.isNull():
            return None
        return (pixmap.width(), pixmap.height())

    def get_image_size(self):
        return self._image_size() or (0, 0)

    def set_tool_cursor(self, cursor):
        """Set the cursor.  Accepts a Qt cursor or a short string."""
        if isinstance(cursor, str):
            cursor = {
                "cross": Qt.CursorShape.CrossCursor,
                "ibeam": Qt.CursorShape.IBeamCursor,
                "hand": Qt.CursorShape.OpenHandCursor,
                "arrow": Qt.CursorShape.ArrowCursor,
            }.get(cursor, Qt.CursorShape.CrossCursor)
        self._cursor = cursor
        if not self._panning and not self._space_pressed:
            self.setCursor(cursor)

    # ------------------------------------------------------------------
    # Zoom / pan
    # ------------------------------------------------------------------
    def _update_zoom(self):
        self._zoom_level = self.transform().m11()
        self.zoom_changed.emit(self._zoom_level)

    def zoom_in(self):
        if not self._has_image:
            return
        if self._zoom_level * ZOOM_STEP <= ZOOM_MAX:
            self.scale(ZOOM_STEP, ZOOM_STEP)
            self._update_zoom()

    def zoom_out(self):
        if not self._has_image:
            return
        if self._zoom_level / ZOOM_STEP >= ZOOM_MIN:
            self.scale(1.0 / ZOOM_STEP, 1.0 / ZOOM_STEP)
            self._update_zoom()

    def reset_zoom(self):
        self.resetTransform()
        self._zoom_level = ZOOM_DEFAULT
        if self._has_image:
            self.centerOn(self._pixmap_item)
        self.zoom_changed.emit(self._zoom_level)

    def fit_to_window(self):
        if not self._has_image:
            return
        pad = ZOOM_FIT_PADDING
        rect = QRectF(self._pixmap_item.pixmap().rect()).adjusted(
            -pad, -pad, pad, pad)
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)
        self._update_zoom()

    def get_zoom_level(self):
        return self._zoom_level

    def get_zoom_percentage(self):
        return f"{self._zoom_level * 100:.0f}%"

    # ------------------------------------------------------------------
    # Coordinate mapping
    # ------------------------------------------------------------------
    def image_pos(self, widget_pos, clamp=False):
        """Map widget coordinates to image pixel coordinates."""
        if not self._has_image:
            return None
        scene_pos = self.mapToScene(widget_pos)
        x, y = scene_pos.x(), scene_pos.y()
        width, height = self.get_image_size()
        inside = 0 <= x < width and 0 <= y < height
        if not inside and not clamp:
            return None
        x = min(max(x, 0), width - 1)
        y = min(max(y, 0), height - 1)
        return QPoint(int(x), int(y))

    # Backwards-compatible aliases
    def map_to_image(self, widget_pos):
        return self.image_pos(widget_pos, clamp=False)

    def map_from_image(self, image_pos):
        point = QPoint(int(image_pos[0]), int(image_pos[1]))
        return self.mapFromScene(point)

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------
    def wheelEvent(self, event):  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            if event.angleDelta().y() > 0:
                self.zoom_in()
            else:
                self.zoom_out()
            event.accept()
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event):  # noqa: N802
        button = event.button()
        if button == Qt.MouseButton.MiddleButton or (
                self._space_pressed
                and button == Qt.MouseButton.LeftButton):
            self._panning = True
            self._pan_start = event.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if button == Qt.MouseButton.LeftButton:
            pos = self.image_pos(event.position().toPoint())
            if pos is not None:
                self._drawing = True
                self.mouse_pressed.emit(pos)
            event.accept()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        pos = event.position().toPoint()

        if self._panning and self._pan_start is not None:
            delta = pos - self._pan_start
            self._pan_start = pos
            self.horizontalScrollBar().setValue(
                self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(
                self.verticalScrollBar().value() - delta.y())
            event.accept()
            return

        img_pos = self.image_pos(pos)
        if img_pos is not None:
            self.mouse_moved.emit(img_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        button = event.button()
        if self._panning and (
                button == Qt.MouseButton.MiddleButton
                or button == Qt.MouseButton.LeftButton):
            self._panning = False
            self._pan_start = None
            self.setCursor(
                Qt.CursorShape.OpenHandCursor
                if self._space_pressed else self._cursor)
            event.accept()
            return

        if button == Qt.MouseButton.LeftButton and self._drawing:
            self._drawing = False
            pos = self.image_pos(event.position().toPoint(), clamp=True)
            if pos is not None:
                self.mouse_released.emit(pos)
            event.accept()
            return

        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        modifiers = event.modifiers()
        if key == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_pressed = True
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            event.accept()
            return
        if modifiers & Qt.KeyboardModifier.ControlModifier:
            if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
                self.zoom_in()
                event.accept()
                return
            if key == Qt.Key.Key_Minus:
                self.zoom_out()
                event.accept()
                return
            if key == Qt.Key.Key_0:
                self.reset_zoom()
                event.accept()
                return
            if key == Qt.Key.Key_F:
                self.fit_to_window()
                event.accept()
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):  # noqa: N802
        if (event.key() == Qt.Key.Key_Space
                and not event.isAutoRepeat()):
            self._space_pressed = False
            if not self._panning:
                self.setCursor(self._cursor)
            event.accept()
            return
        super().keyReleaseEvent(event)

    def focusOutEvent(self, event):  # noqa: N802
        self._space_pressed = False
        if not self._panning:
            self.setCursor(self._cursor)
        super().focusOutEvent(event)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self.viewport())
        painter.fillRect(self.viewport().rect(), QColor("#1e272e"))
        painter.end()
        super().paintEvent(event)
