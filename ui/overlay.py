"""Selección de captura: un overlay por monitor con una selección compartida.

Todas las coordenadas de la sesión son píxeles físicos relativos a la imagen
del escritorio virtual, de modo que las escalas DPI mezcladas no desplazan nada.
"""

from PyQt6.QtCore import (
    QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal,
)
from PyQt6.QtGui import (
    QColor, QCursor, QFont, QGuiApplication, QPainter, QPen, QPixmap,
)
from PyQt6.QtWidgets import QLabel, QWidget

from core import capture, ocr_engine
from ui import tasks
from ui.capture_tools import TOOL_KEYS, CaptureTools
from ui.qt_utils import to_qimage
from ui.text_layer import TextLayer
from utils import win32

ACCENT = QColor("#5b8cff")
CLICK_SLOP = 4
LOUPE_PIXELS = 15
LOUPE_SIZE = 135
HANDLE_REACH = 8            # píxeles físicos alrededor de cada tirador
# Tiradores en sentido horario desde arriba a la izquierda: qué bordes mueven.
HANDLES = [("l", "t"), ("", "t"), ("r", "t"), ("r", ""),
           ("r", "b"), ("", "b"), ("l", "b"), ("l", "")]
HANDLE_CURSORS = [
    Qt.CursorShape.SizeFDiagCursor, Qt.CursorShape.SizeVerCursor,
    Qt.CursorShape.SizeBDiagCursor, Qt.CursorShape.SizeHorCursor,
] * 2

READ_DELAY = 300     # ms con la región quieta antes de leer su texto

class CaptureSession(QObject):
    captured = pyqtSignal(object)   # ndarray BGR
    cancelled = pyqtSignal()

    def __init__(self, image=None, origin=(0, 0), monitors=None, windows=None,
                 confirm=False, settings=None):
        super().__init__()
        self.settings = settings    # sin ajustes no se puede anotar ni leer texto
        self.base = None            # captura sin anotaciones
        self.items = []             # (tipo, estado) de lo anotado
        self.modified = False       # anotada, censurada o traducida
        self.confirm = confirm      # ajustar la región antes de capturarla
        self.region = None          # región pendiente de confirmar
        self.action = ""            # acción elegida; vacía = la de Ajustes
        self.taken = None           # QRect capturado, en la imagen
        self._grab = None           # (tirador o "move", región inicial, punto)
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
        self._text = None           # (región, TextLayer) leído por adelantado
        self._reading_region = None
        self._text_drag = None       # herramientas que reciben el arrastre
        self._read_timer = QTimer(self)
        self._read_timer.setSingleShot(True)
        self._read_timer.setInterval(READ_DELAY)
        self._read_timer.timeout.connect(self._read_ahead)

    # -- texto por adelantado ------------------------------------------
    def _schedule_reading(self):
        settings, region = self.settings, self.region
        if (settings is None or not settings.get("ocr_prefetch") or self._done
                or region is None or self._grab is not None
                or region == self._reading_region
                or not any(m.contains(region) for m in self.monitors)):
            return
        self._reading_region = QRect(region)
        self._read_timer.start()

    def _read_ahead(self):
        region = self._reading_region
        if self._done or region != self.region or self.tools() is not None:
            self._reading_region = None
            return
        image = capture.crop(self.image, region.x(), region.y(),
                             region.x() + region.width(),
                             region.y() + region.height())
        language = self.settings.get("ocr_language")
        engine = self.settings.get("ocr_engine")

        def done(result, error):
            if not error and not self._done and region == self.region:
                self._text = (region, TextLayer(result["segments"], result["words"]))
                self._update()

        tasks.run(self, lambda: ocr_engine.recognize(
            image, language, engine=engine), done)

    def ready_text(self):
        """El texto ya leído de la región actual, o None."""
        if self._text is None or self._text[0] != self.region:
            return None
        return self._text[1]

    def text_at(self, point):
        layer = self.ready_text()
        if layer is None:
            return False
        local = QPointF(point - self.region.topLeft())
        return any(line.rect.contains(local) for line in layer.lines)

    def _local(self, point):
        return QPointF(point - self.region.topLeft())

    def _select_text(self):
        """Arrastrar sobre una palabra la selecciona, sin pulsar nada antes."""
        for overlay in self.overlays:
            if overlay.monitor.contains(self.region):
                if overlay.tools.select_text(self._local(self.cursor)):
                    self._text_drag = overlay.tools
                return self._text_drag is not None
        return False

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
        self._schedule_reading()
        for overlay in self.overlays:
            overlay.refresh()

    def screen_point(self, point):
        """Punto de la imagen -> coordenadas lógicas de pantalla de Qt."""
        x, y = point.x() + self.origin[0], point.y() + self.origin[1]
        for screen in QGuiApplication.screens():
            area, ratio = screen.geometry(), screen.devicePixelRatio()
            # Qt conserva el origen nativo de cada pantalla y escala su interior.
            if (area.x() <= x < area.x() + area.width() * ratio
                    and area.y() <= y < area.y() + area.height() * ratio):
                return (int(area.x() + (x - area.x()) / ratio),
                        int(area.y() + (y - area.y()) / ratio))
        return None

    def bounds(self):
        return QRect(0, 0, self.image.shape[1], self.image.shape[0])

    def _finish(self):
        self._done = True
        self._read_timer.stop()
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
        if self.region is not None:
            return self.region
        if not self.dragging():
            return self.hovered_rect()
        left, right = sorted((self.start.x(), self.cursor.x()))
        top, bottom = sorted((self.start.y(), self.cursor.y()))
        return QRect(left, top, right - left + 1, bottom - top + 1) & self.bounds()

    def tools(self):
        """Las herramientas del overlay que está anotando o mostrando texto."""
        for overlay in self.overlays:
            if overlay.tools.locked():
                return overlay.tools
        return None

    def dragging_region(self):
        return self._grab is not None

    def handle_points(self):
        r = self.region
        xs = {"l": r.left(), "": r.center().x(), "r": r.right()}
        ys = {"t": r.top(), "": r.center().y(), "b": r.bottom()}
        return [QPoint(xs[h], ys[v]) for h, v in HANDLES]

    def hit_test(self, point):
        """Índice de tirador, "move" dentro de la región o None fuera."""
        for index, handle in enumerate(self.handle_points()):
            if (abs(handle.x() - point.x()) <= HANDLE_REACH
                    and abs(handle.y() - point.y()) <= HANDLE_REACH):
                return index
        return "move" if self.region.contains(point) else None

    def _adjust(self):
        grab, start, origin = self._grab
        delta = self.cursor - origin
        bounds = self.bounds()
        if grab == "move":
            rect = start.translated(delta)
            rect.moveLeft(max(0, min(rect.left(), bounds.width() - rect.width())))
            rect.moveTop(max(0, min(rect.top(), bounds.height() - rect.height())))
        else:
            horizontal, vertical = HANDLES[grab]
            left, top = start.left(), start.top()
            right, bottom = start.right(), start.bottom()
            if horizontal == "l":
                left += delta.x()
            elif horizontal == "r":
                right += delta.x()
            if vertical == "t":
                top += delta.y()
            elif vertical == "b":
                bottom += delta.y()
            left, right = sorted((left, right))
            top, bottom = sorted((top, bottom))
            rect = QRect(left, top, right - left + 1, bottom - top + 1) & bounds
        self.region = rect

    def nudge(self, dx, dy, resize=False):
        """Flechas sobre la región pendiente: mover o cambiar el tamaño."""
        rect = QRect(self.region)
        bounds = self.bounds()
        if resize:
            rect.setWidth(max(1, rect.width() + dx))
            rect.setHeight(max(1, rect.height() + dy))
            self.region = rect & bounds
        else:
            rect.translate(dx, dy)
            rect.moveLeft(max(0, min(rect.left(), bounds.width() - rect.width())))
            rect.moveTop(max(0, min(rect.top(), bounds.height() - rect.height())))
            self.region = rect
        self._update()

    def reset_region(self):
        self.region = self.start = self._grab = None
        self._update()

    def move(self, point):
        self.cursor.setX(int(point[0]))
        self.cursor.setY(int(point[1]))
        if self._grab is not None:
            self._adjust()
        elif self._text_drag is not None:
            self._text_drag.canvas.drag(self._local(self.cursor))
        self._update()

    def press(self, point):
        self.move(point)
        if self.tools() is not None:
            return
        if self.region is not None:
            grab = self.hit_test(self.cursor)
            if grab == "move" and self.text_at(self.cursor) and self._select_text():
                return
            if grab is not None:
                self._grab = (grab, QRect(self.region), QPoint(self.cursor))
                return
            self.region = None
        self.start = QPointF(*point).toPoint()

    def release(self, point):
        if self._text_drag is not None:
            self.move(point)
            tools, self._text_drag = self._text_drag, None
            tools.canvas.release()
            return
        if self._grab is not None:
            self.move(point)
            self._grab = None
            self._update()
            return
        if self.start is None:
            return
        self.move(point)
        rect = self.selection()
        if self.confirm and not rect.isEmpty():
            self.region, self.start = QRect(rect), None
            self._update()
        else:
            self.take(rect)

    def take(self, rect, action=""):
        if self._done:
            return
        tools = self.tools()
        if tools is not None and tools.canvas is not None and tools.canvas.busy:
            # Copiar ahora dejaría escapar lo que aún no se ha tapado.
            tools.wait_notice()
            return
        result = capture.crop(self.image, rect.x(), rect.y(),
                              rect.x() + rect.width(), rect.y() + rect.height())
        if result is None:
            self.cancel()
            return
        self.base = result
        if tools is not None and tools.canvas is not None:
            result = tools.canvas.render_image()
            self.base = tools.canvas.base
            self.items = [(i.kind, i.state()) for i in tools.annotations()]
            self.modified = tools.modified()
        self.action = action
        self.taken = QRect(rect) & self.bounds()
        self._finish()
        self.captured.emit(result)

    def choose(self, action):
        """Botón o tecla sobre la región pendiente."""
        if action == "cancel":
            self.cancel()
        elif self.region is not None:
            self.take(self.region, action)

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
        self.tools = CaptureTools(self)
        self.toolbar = self.tools.actions

    def refresh(self):
        self.tools.place()
        session = self.session
        shape = Qt.CursorShape.CrossCursor
        if session.tools() is not None:
            shape = Qt.CursorShape.ArrowCursor
        elif session.region is not None:
            grab = (session._grab[0] if session._grab
                    else session.hit_test(session.cursor))
            if grab == "move" and session.text_at(session.cursor):
                shape = Qt.CursorShape.IBeamCursor
            elif grab == "move":
                shape = Qt.CursorShape.SizeAllCursor
            elif grab is not None:
                shape = HANDLE_CURSORS[grab]
        self.setCursor(shape)
        self.update()

    def _physical(self):
        x, y = win32.cursor_position()
        return (x - self.session.origin[0], y - self.session.origin[1])

    def to_local(self, rect):
        sx = self.width() / self.monitor.width()
        sy = self.height() / self.monitor.height()
        return QRectF((rect.x() - self.monitor.x()) * sx,
                      (rect.y() - self.monitor.y()) * sy,
                      rect.width() * sx, rect.height() * sy)

    # -- eventos -------------------------------------------------------
    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.RightButton:
            if self.session.region is not None:
                self._back()
            else:
                self.session.cancel()
        elif event.button() == Qt.MouseButton.LeftButton:
            self.session.press(self._physical())

    def mouseMoveEvent(self, event):  # noqa: N802
        self.session.move(self._physical())

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.session.release(self._physical())

    def _back(self):
        """Un paso atrás: cerrar lo abierto o volver a elegir la región."""
        tools = self.session.tools()
        if not (tools.escape() if tools else self.tools.escape()):
            self.session.reset_region()

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        session = self.session
        if (event.button() == Qt.MouseButton.LeftButton
                and session.region is not None and session.tools() is None
                and session.region.contains(QPoint(*self._physical()))):
            session.choose("")
        else:
            self.mousePressEvent(event)

    def _region_key(self, event):
        """Teclas con una región pendiente."""
        key, session = event.key(), self.session
        tools = session.tools() or self.tools
        control = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        steps = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0),
                 Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}
        if key == Qt.Key.Key_Escape:
            self._back()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            session.choose("")
        elif control:
            if key == Qt.Key.Key_C:
                if not tools.copy_text():
                    session.choose("copy")
            elif key == Qt.Key.Key_A and tools.canvas:
                tools.canvas.select_all_text()
            elif key == Qt.Key.Key_S:
                session.choose("save")
            elif key == Qt.Key.Key_E:
                session.choose("edit")
            elif key == Qt.Key.Key_L:
                session.choose("lens")
            elif key == Qt.Key.Key_T:
                tools.translate() if shift else tools.read_text()
            elif key == Qt.Key.Key_H:
                tools.censor()
            elif key == Qt.Key.Key_Z:
                tools.redo() if shift else tools.undo()
            elif key == Qt.Key.Key_Y:
                tools.redo()
            elif key in steps and session.tools() is None:
                session.nudge(steps[key][0] * 10, steps[key][1] * 10, shift)
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) and tools.canvas:
            tools.canvas.delete_selected()
        elif key in steps:
            if tools.canvas:
                tools.canvas.nudge(*steps[key])
            elif session.tools() is None:
                session.nudge(*steps[key], shift)
        elif key == Qt.Key.Key_F:
            session.choose("pin")
        elif key in TOOL_KEYS:
            tools.select_tool(TOOL_KEYS[key])

    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        session = self.session
        if session.region is not None:
            self._region_key(event)
            return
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

    def wheelEvent(self, event):  # noqa: N802
        tools = self.session.tools()
        if tools is not None:
            tools.change_width(1 if event.angleDelta().y() > 0 else -1)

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
            target = self.to_local(visible)
            painter.drawPixmap(target, session.pixmap, QRectF(visible))
            painter.setPen(QPen(ACCENT, 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self.to_local(selection).adjusted(1, 1, -1, -1))

        adjusting = session.region is not None
        locked = session.tools() is not None
        if adjusting and not locked:
            self._draw_text_hints(painter)
            self._draw_handles(painter)
        here = self.monitor.contains(session.cursor)
        if here or (adjusting and not visible.isEmpty()):
            self._draw_size(painter, selection)
        if here and (not adjusting or session._grab is not None):
            self._draw_loupe(painter)
        if session.start is None:
            self._draw_hint(painter)

    def _draw_text_hints(self, painter):
        """Señala lo que ya se puede seleccionar."""
        layer = self.session.ready_text()
        if layer is None or not self.monitor.contains(self.session.region):
            return
        tint = QColor(ACCENT)
        tint.setAlpha(34)
        origin = self.session.region.topLeft()
        for line in layer.lines:
            box = line.rect.toAlignedRect().translated(origin)
            painter.fillRect(self.to_local(box), tint)

    def _draw_handles(self, painter):
        painter.setPen(QPen(ACCENT, 1.5))
        painter.setBrush(QColor("#ffffff"))
        for point in self.session.handle_points():
            center = self.to_local(QRect(point, point)).center()
            painter.drawRect(QRectF(center.x() - 4, center.y() - 4, 8, 8))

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
        local = self.to_local(selection)
        y = local.top() - 32 if local.top() > 40 else local.top() + 8
        self._pill(painter, local.left(), y,
                   f"{selection.width()} × {selection.height()}")

    def _draw_hint(self, painter):
        tools = self.session.tools()
        if tools is not None and tools.canvas.tool == "textsel":
            text = ("Arrastra sobre el texto  ·  Doble clic palabra  ·  "
                    "Ctrl+A todo  ·  Ctrl+C copiar  ·  Esc atrás")
        elif tools is not None:
            text = ("Enter aceptar  ·  Ctrl+C copiar  ·  Rueda grosor  ·  "
                    "Ctrl+Z deshacer  ·  Esc atrás")
        elif self.session.region is not None:
            text = ("Arrastra para ajustar  ·  Enter o doble clic aceptar  ·  "
                    "A flecha, R rectángulo, T texto, P pixelar  ·  Esc volver")
        else:
            text = ("Arrastra para una región  ·  Clic para la ventana  ·  "
                    "Enter pantalla  ·  A todo  ·  C copiar color  ·  Esc salir")
        painter.setFont(QFont("Segoe UI", 9))
        width = painter.fontMetrics().horizontalAdvance(text) + 20
        self._pill(painter, (self.width() - width) / 2, 22, text)

    def _draw_loupe(self, painter):
        session = self.session
        local = self.to_local(QRect(session.cursor, session.cursor))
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
    cancelled = pyqtSignal()

    def __init__(self, seconds):
        super().__init__(None, Qt.WindowType.FramelessWindowHint
                         | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool
                         | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet("background: #1d2027; color: white; font-size: 34px;"
                           " font-weight: 600; border: 2px solid #5b8cff;")
        self.setFixedSize(92, 92)
        screen = (QGuiApplication.screenAt(QCursor.pos())
                  or QGuiApplication.primaryScreen()).availableGeometry()
        self.move(screen.right() - 120, screen.bottom() - 120)
        self._left = seconds
        self._cancelled = False
        self.setText(str(seconds))
        self.setToolTip("Clic para cancelar")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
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
        QTimer.singleShot(150, self._complete)

    def _complete(self):
        if not self._cancelled:
            self.finished.emit()

    def cancel(self):
        if not self._cancelled:
            self._cancelled = True
            self._timer.stop()
            self.hide()
            self.cancelled.emit()

    def mousePressEvent(self, event):  # noqa: N802
        self.cancel()
