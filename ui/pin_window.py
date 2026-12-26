"""Captura fijada: flota sobre las demás ventanas."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication, QKeySequence, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QMenu, QWidget

from ui.qt_utils import to_qimage
from ui.theme import theme

_pins = set()


class PinWindow(QWidget):
    def __init__(self, image, position=None):
        """`position` es (x, y) de pantalla; sin ella se centra."""
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.pixmap = QPixmap.fromImage(to_qimage(image))
        self.ratio = self.devicePixelRatioF()
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.scale = min(1.0, screen.width() * 0.6 * self.ratio / self.pixmap.width(),
                         screen.height() * 0.6 * self.ratio / self.pixmap.height())
        self._drag = None
        self._resize()
        if position is None:
            self.move(screen.center() - self.rect().center())
        else:
            self.move(*position)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip("Arrastra para mover · rueda para escalar · Ctrl+C copia · Esc cierra")
        _pins.add(self)
        self.destroyed.connect(lambda _=None, pin=self: _pins.discard(pin))

    def _resize(self):
        self.resize(max(40, int(self.pixmap.width() * self.scale / self.ratio)),
                    max(30, int(self.pixmap.height() * self.scale / self.ratio)))

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(self.rect(), self.pixmap)
        painter.setPen(QPen(theme.color("accent"), 1))
        painter.drawRect(self.rect().adjusted(0, 0, -1, -1))

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._drag is not None:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._drag = None

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        self.close()

    def wheelEvent(self, event):  # noqa: N802
        factor = 1.1 if event.angleDelta().y() > 0 else 1 / 1.1
        self.scale = max(0.1, min(4.0, self.scale * factor))
        self._resize()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
        elif event.matches(QKeySequence.StandardKey.Copy):
            QGuiApplication.clipboard().setPixmap(self.pixmap)

    def contextMenuEvent(self, event):  # noqa: N802
        menu = QMenu(self)
        menu.addAction("Copiar", lambda: QGuiApplication.clipboard().setPixmap(self.pixmap))
        menu.addAction("Cerrar", self.close)
        menu.exec(event.globalPos())
