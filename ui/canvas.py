"""Lienzo del editor: zoom, desplazamiento, herramientas y selección."""

import numpy as np
from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QUndoStack,
)
from PyQt6.QtWidgets import (
    QFrame, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QPlainTextEdit,
)

from config import MAX_UNDO, MIN_CROP, ZOOM_MAX, ZOOM_MIN, ZOOM_STEP
from core import capture, imaging
from ui.commands import AddItem, EditItem, RemoveItem, ReplaceBase
from ui.items import BOXES, CENSORS, SEGMENTS, Annotation, text_font
from ui.qt_utils import to_array, to_qimage
from ui.theme import theme

DRAG_TOOLS = SEGMENTS | BOXES | {"pen"}
HANDLE_PX = 9


class TextEditor(QPlainTextEdit):
    """Edición de texto en el propio lienzo. Enter confirma, Mayús+Enter salta."""

    done = pyqtSignal(bool)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.done.emit(False)
        elif (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
              and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.done.emit(True)
        else:
            super().keyPressEvent(event)

    def event(self, event):
        # Evita que Esc, Supr o las letras activen atajos de la ventana.
        if event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        return super().event(event)

    def focusOutEvent(self, event):  # noqa: N802
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:
            self.done.emit(True)


class Canvas(QGraphicsView):
    zoom_changed = pyqtSignal(float)
    cursor_moved = pyqtSignal(int, int)
    selection_changed = pyqtSignal(object)
    color_picked = pyqtSignal(str)
    region_selected = pyqtSignal(object)       # (x1, y1, x2, y2) para OCR
    crop_pending = pyqtSignal(bool)
    text_changed = pyqtSignal()                # capa de texto o selección
    text_needed = pyqtSignal()                 # hay que leer la imagen

    def __init__(self, image, parent=None):
        super().__init__(parent)
        scene = QGraphicsScene(self)
        self.setScene(scene)
        self._background = QGraphicsPixmapItem()
        self._background.setZValue(0)
        scene.addItem(self._background)

        self.undo_stack = QUndoStack(self)
        self.undo_stack.setUndoLimit(MAX_UNDO)
        self.undo_stack.indexChanged.connect(self._after_history)

        self.base = None
        self.base_version = 0
        self.tool = "arrow"
        self.reading = False
        self.text_selection = None      # ((línea, col), (línea, col))
        self._layers = []               # [(imagen, TextLayer)]
        self._layer = None              # la de la imagen actual
        self.busy = False       # traducción o censura en curso: no exportar
        self.items_list = []
        self.selected = None
        self.style = {"color": "#ff3b30", "width": 4, "filled": False,
                      "font_size": 24}
        self.lasso = False
        self.text_boxes = []            # resaltado de OCR; nunca se exporta

        self._mode = None               # draw | move | handle | pan | stroke | region
        self._origin = None
        self._draft = None
        self._before = None
        self._handle = -1
        self._stroke = []
        self._region = None
        self._crop = None
        self._space = False
        self._fit_mode = True
        self._editor = None
        self._editing_item = None

        self.setRenderHints(QPainter.RenderHint.Antialiasing
                            | QPainter.RenderHint.SmoothPixmapTransform)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setTransformationAnchor(
            QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
        self.set_base(image)
        self.set_tool("arrow")

    # -- documento -----------------------------------------------------
    def set_base(self, image, shift=(0, 0)):
        resized = self.base is None or self.base.shape != image.shape
        self.base = image
        self.base_version += 1
        self._background.setPixmap(QPixmap.fromImage(to_qimage(image)))
        h, w = image.shape[:2]
        self.scene().setSceneRect(QRectF(0, 0, w, h))
        if shift != (0, 0):
            for item in self.items_list:
                item.translate(*shift)
        self.text_boxes = []
        self._use_layer()
        if resized:
            self.fit()
        self.viewport().update()

    # -- texto seleccionable --------------------------------------------
    def remember_text(self, image, layer):
        self._layers = [(i, l) for i, l in self._layers if i is not image][-3:]
        self._layers.append((image, layer))
        self._use_layer()

    def _use_layer(self):
        self.text_selection = None
        self._layer = next(
            (layer for image, layer in reversed(self._layers)
             if image.shape == self.base.shape and np.array_equal(image, self.base)),
            None)
        if self._layer is None and self.tool == "textsel":
            self.text_needed.emit()
        self.text_changed.emit()

    def text_layer(self):
        """La capa de la imagen actual, sin lo que se haya censurado."""
        if self._layer is None:
            return None
        return self._layer.without(
            [i.rect() for i in self.items_list if i.kind in CENSORS])

    def has_text(self):
        layer = self.text_layer()
        return bool(layer and layer.lines)

    def selecting(self):
        return self._mode == "textsel"

    def selected_text(self):
        layer = self.text_layer()
        return layer.text(self.text_selection) if layer else ""

    def all_text(self):
        layer = self.text_layer()
        return layer.text(layer.everything()) if layer else ""

    def select_all_text(self):
        layer = self.text_layer()
        self.text_selection = layer.everything() if layer else None
        self._text_updated()

    def selection_area(self):
        layer = self.text_layer()
        rects = layer.rects(self.text_selection) if layer else []
        area = QRectF()
        for rect in rects:
            area = area.united(rect)
        return area if rects else None

    def _text_updated(self):
        self.viewport().update()
        self.text_changed.emit()

    def source(self):
        return self.base, self.base_version

    def attach(self, item):
        if item not in self.items_list:
            self.items_list.append(item)
            self.scene().addItem(item)
        self.items_changed()

    def detach(self, item):
        if item in self.items_list:
            self.items_list.remove(item)
            self.scene().removeItem(item)
        if self.selected is item:
            self.select(None)
        self.items_changed()

    def items_changed(self):
        self.text_selection = None      # una censura pudo cambiar lo legible
        self.viewport().update()
        self.text_changed.emit()

    def _after_history(self, _index):
        self.selection_changed.emit(self.selected)
        self.viewport().update()

    def censored_image(self):
        """Captura solo con las censuras: lo que OCR y análisis pueden leer."""
        hidden = [i for i in self.items_list if i.kind not in CENSORS]
        for item in hidden:
            item.hide()
        try:
            return self.render_image()
        finally:
            for item in hidden:
                item.show()

    def render_image(self):
        """Imagen final (BGR) con las anotaciones; sin tiradores ni resaltados."""
        self.commit_text()
        h, w = self.base.shape[:2]
        output = QImage(w, h, QImage.Format.Format_RGB32)
        output.fill(QColor("#000000"))
        painter = QPainter(output)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.scene().render(painter, QRectF(0, 0, w, h), QRectF(0, 0, w, h))
        painter.end()
        return to_array(output)

    def next_step_number(self):
        return max((i.data["number"] for i in self.items_list
                    if i.kind == "step"), default=0) + 1

    # -- herramientas y selección --------------------------------------
    def set_tool(self, tool):
        self.commit_text()
        self.cancel_crop()
        self.tool = tool
        if tool != "select":
            self.select(None)
        self.text_selection = None
        self._apply_cursor()
        if tool == "textsel" and self._layer is None:
            self.text_needed.emit()
        self._text_updated()

    def _apply_cursor(self):
        if self._space:
            shape = Qt.CursorShape.OpenHandCursor
        elif self.tool == "select":
            shape = Qt.CursorShape.ArrowCursor
        elif self.tool in ("text", "textsel"):
            shape = Qt.CursorShape.IBeamCursor
        else:
            shape = Qt.CursorShape.CrossCursor
        self.viewport().setCursor(shape)

    def select(self, item):
        if item is not self.selected:
            self.selected = item
            self.selection_changed.emit(item)
        self.viewport().update()

    def apply_style(self, **changes):
        """Cambia el estilo activo y, si hay selección, el del objeto."""
        self.style.update(changes)
        item = self.selected
        if item is None:
            return
        changes = {k: v for k, v in changes.items() if k in item.data}
        if not changes or all(item.data[k] == v for k, v in changes.items()):
            return
        before = item.state()
        after = {**item.state(), **changes}
        self.undo_stack.push(EditItem(self, item, before, after,
                                      merge_key="style-" + "".join(changes)))

    def delete_selected(self):
        if self.selected is not None:
            self.undo_stack.push(RemoveItem(self, self.selected))

    def duplicate_selected(self):
        item = self.selected
        if item is None:
            return
        data = item.state()
        data["points"] = [(x + 16, y + 16) for x, y in data["points"]]
        if item.kind == "step":
            data["number"] = self.next_step_number()
        clone = Annotation(item.kind, data, self.source)
        self.undo_stack.push(AddItem(self, clone, "Duplicar"))
        self.select(clone)

    def nudge(self, dx, dy):
        item = self.selected
        if item is None:
            return False
        before = item.state()
        after = item.state()
        after["points"] = [(x + dx, y + dy) for x, y in after["points"]]
        self.undo_stack.push(EditItem(self, item, before, after, "nudge"))
        return True

    def item_at(self, point):
        for item in sorted(self.items_list, key=lambda i: i.zValue())[::-1]:
            if item.shape().contains(point):
                return item
        return None

    def _handle_at(self, point, handles):
        reach = HANDLE_PX / self.transform().m11()
        for index, handle in enumerate(handles):
            if (abs(handle.x() - point.x()) <= reach
                    and abs(handle.y() - point.y()) <= reach):
                return index
        return -1

    # -- recorte -------------------------------------------------------
    def cancel_crop(self):
        if self._crop is not None:
            self._crop = None
            self.crop_pending.emit(False)
            self.viewport().update()

    def set_crop(self, rect):
        rect = rect.normalized() & self.scene().sceneRect()
        valid = rect.width() >= MIN_CROP and rect.height() >= MIN_CROP
        self._crop = rect if valid else None
        self.crop_pending.emit(valid)
        self.viewport().update()

    def apply_crop(self):
        if self._crop is None:
            return
        r = self._crop.toAlignedRect()
        result = capture.crop(self.base, r.left(), r.top(),
                              r.left() + r.width(), r.top() + r.height())
        offset = (max(0, r.left()), max(0, r.top()))
        self._crop = None
        self.crop_pending.emit(False)
        if result is not None:
            self.undo_stack.push(ReplaceBase(self, result, offset, "Recortar"))
            self.fit()

    def _crop_handles(self):
        if self._crop is None:
            return []
        r = self._crop
        return [r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft()]

    # -- texto ---------------------------------------------------------
    def begin_text(self, point, item=None):
        self.commit_text()
        data = item.data if item else {**self.style, "text": ""}
        anchor = item.points()[0] if item else point
        editor = TextEditor(self.viewport())
        editor.setPlainText(data["text"])
        font = text_font(data["font_size"] * self.transform().m11())
        editor.setFont(font)
        editor.setStyleSheet(
            f"QPlainTextEdit {{ background: rgba(20,22,28,215); color: white;"
            f" font-size: {font.pixelSize()}px; border: 1px solid #5b8cff; }}")
        where = self.mapFromScene(anchor)
        area = self.viewport().size()
        width = min(area.width(), max(220, min(520, area.width() - where.x())))
        height = min(area.height(), max(70, int(font.pixelSize() * 3)))
        editor.move(max(0, min(where.x(), area.width() - width)),
                    max(0, min(where.y(), area.height() - height)))
        editor.resize(width, height)
        editor.done.connect(self.commit_text)
        self._editor, self._editing_item = editor, item
        self._text_anchor = anchor
        if item:
            item.hide()
        editor.show()
        editor.setFocus()

    def commit_text(self, accept=True):
        editor, item = self._editor, self._editing_item
        if editor is None:
            return
        self._editor = self._editing_item = None
        text = editor.toPlainText().rstrip()
        editor.hide()
        editor.deleteLater()
        if item:
            item.show()
            if accept and not text.strip():
                self.undo_stack.push(RemoveItem(self, item))
            elif accept and text != item.data["text"]:
                self.undo_stack.push(EditItem(
                    self, item, item.state(), {**item.state(), "text": text}))
        elif accept and text.strip():
            data = {"points": [(self._text_anchor.x(), self._text_anchor.y())],
                    "text": text, **self.style}
            new = Annotation("text", data, self.source)
            self.undo_stack.push(AddItem(self, new, "Texto"))
            self.select(new)
        self.setFocus()

    # -- ratón ---------------------------------------------------------
    def mousePressEvent(self, event):  # noqa: N802
        button = event.button()
        if button == Qt.MouseButton.MiddleButton or (
                self._space and button == Qt.MouseButton.LeftButton):
            self._mode = "pan"
            self._origin = event.position()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if button != Qt.MouseButton.LeftButton:
            return
        if self._editor is not None:
            self.commit_text()
            return
        self.setFocus()
        self.press(self.mapToScene(event.position().toPoint()))

    def press(self, point):
        self._origin = point
        self.text_boxes = []
        if self.tool == "textsel":
            self._start_selection(point)
            return
        inside = self.scene().sceneRect().contains(point)

        if self.selected is not None:
            self._handle = self._handle_at(point, self.selected.handles())
            if self._handle >= 0:
                self._mode, self._before = "handle", self.selected.state()
                return

        if self.tool == "select":
            item = self.item_at(point)
            self.select(item)
            if item:
                self._mode, self._before = "move", item.state()
        elif self.tool == "crop":
            index = self._handle_at(point, self._crop_handles())
            if index >= 0:
                self._origin = self._crop_handles()[(index + 2) % 4]
            self._mode = "crop"
        elif not inside:
            return
        elif self.tool == "text":
            item = self.item_at(point)
            self.begin_text(point, item if item and item.kind == "text" else None)
        elif self.tool == "step":
            data = {"points": [(point.x(), point.y())], **self.style,
                    "number": self.next_step_number()}
            item = Annotation("step", data, self.source)
            self.undo_stack.push(AddItem(self, item, "Paso"))
            self.select(item)
        elif self.tool == "eyedropper":
            # El borde derecho e inferior cuentan como "dentro" de la escena.
            height, width = self.base.shape[:2]
            row = min(height - 1, max(0, int(point.y())))
            column = min(width - 1, max(0, int(point.x())))
            b, g, r = (int(v) for v in self.base[row, column])
            self.color_picked.emit(f"#{r:02x}{g:02x}{b:02x}")
        elif self.tool == "erase":
            self._mode, self._stroke = "stroke", [(point.x(), point.y())]
        elif self.tool in DRAG_TOOLS:
            self.select(None)
            data = {"points": [(point.x(), point.y())] * 2, **self.style}
            self._draft = Annotation(self.tool, data, self.source)
            self.scene().addItem(self._draft)
            self._mode = "draw"

    def _start_selection(self, point):
        layer = self.text_layer()
        position = layer.position(point) if layer else None
        self.text_selection = None
        if position is not None:
            self._mode = "textsel"
            self._anchor = position
        self._text_updated()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._mode == "pan":
            delta = event.position() - self._origin
            self._origin = event.position()
            for bar, step in ((self.horizontalScrollBar(), delta.x()),
                              (self.verticalScrollBar(), delta.y())):
                bar.setValue(bar.value() - int(step))
            return
        point = self.mapToScene(event.position().toPoint())
        self.cursor_moved.emit(int(point.x()), int(point.y()))
        self.drag(point, bool(event.modifiers()
                              & Qt.KeyboardModifier.ShiftModifier))

    def drag(self, point, constrain=False):
        if self._mode is None:
            return
        if self._mode == "textsel":
            layer = self.text_layer()
            position = layer.position(point) if layer else None
            if position is not None:
                self.text_selection = ((self._anchor, position)
                                       if position != self._anchor else None)
                self._text_updated()
            return
        if constrain and self._mode == "draw" and self.tool != "pen":
            point = self._constrained(point)
        if self._mode == "draw":
            if self.tool == "pen":
                points = self._draft.data["points"]
                self._draft.update_data(points=points + [(point.x(), point.y())])
            else:
                self._draft.update_data(points=[
                    (self._origin.x(), self._origin.y()), (point.x(), point.y())])
        elif self._mode == "handle":
            self.selected.drag_handle(self._handle, point)
        elif self._mode == "move":
            delta = point - self._origin
            self.selected.update_data(points=[
                (x + delta.x(), y + delta.y()) for x, y in self._before["points"]])
        elif self._mode == "crop":
            self.set_crop(QRectF(self._origin, point))
        elif self._mode == "stroke":
            self._stroke.append((point.x(), point.y()))
        elif self._mode == "region":
            self._region = QRectF(self._origin, point)
        self.viewport().update()

    def _constrained(self, point):
        """Mayús: cuadrados/círculos perfectos y líneas cada 45°."""
        dx, dy = point.x() - self._origin.x(), point.y() - self._origin.y()
        side = max(abs(dx), abs(dy))
        if self.tool in SEGMENTS:
            if abs(dx) > 2 * abs(dy):
                dy = 0
            elif abs(dy) > 2 * abs(dx):
                dx = 0
            else:
                dx, dy = side if dx >= 0 else -side, side if dy >= 0 else -side
        else:
            dx, dy = side if dx >= 0 else -side, side if dy >= 0 else -side
        return QPointF(self._origin.x() + dx, self._origin.y() + dy)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._mode == "pan":
            self._mode = None
            self._apply_cursor()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self.release()

    def release(self):
        mode, self._mode = self._mode, None
        if mode == "draw":
            draft, self._draft = self._draft, None
            self.scene().removeItem(draft)
            if draft.outline().width() + draft.outline().height() >= 4:
                self.undo_stack.push(AddItem(self, draft, "Dibujar"))
                if draft.kind != "pen":
                    self.select(draft)
        elif mode in ("move", "handle"):
            after = self.selected.state()
            if after != self._before:
                self.undo_stack.push(
                    EditItem(self, self.selected, self._before, after))
        elif mode == "stroke":
            self._erase()
        elif mode == "textsel":
            self._text_updated()
        elif mode == "region":
            rect = self._region.normalized() & self.scene().sceneRect()
            self._region = None
            if rect.width() >= 8 and rect.height() >= 8:
                self.region_selected.emit((int(rect.left()), int(rect.top()),
                                           int(rect.right()), int(rect.bottom())))
        self.viewport().update()

    def _erase(self):
        points, self._stroke = self._stroke, []
        if self.lasso:
            if len(points) < 3:
                return
            mask = imaging.lasso_mask(self.base.shape, points)
        else:
            mask = imaging.stroke_mask(self.base.shape, points, self.brush_size())
        self.undo_stack.push(ReplaceBase(
            self, imaging.inpaint(self.base, mask), text="Borrado mágico"))

    def brush_size(self):
        return self.style["width"] * 6

    def double_click_text(self, point):
        """Doble clic: la palabra; otro más: la línea."""
        layer = self.text_layer()
        position = layer.position(point) if layer else None
        if position is None:
            return
        word = layer.word_at(position)
        self.text_selection = (layer.line_at(position)
                               if self.text_selection == word else word)
        self._mode = None
        self._text_updated()

    def mouseDoubleClickEvent(self, event):  # noqa: N802
        point = self.mapToScene(event.position().toPoint())
        if self.tool == "textsel":
            self.double_click_text(point)
            return
        item = self.item_at(point)
        if item and item.kind == "text" and self.tool in ("select", "text"):
            self.begin_text(point, item)
        else:
            self.mousePressEvent(event)

    # -- teclado, zoom -------------------------------------------------
    def keyPressEvent(self, event):  # noqa: N802
        key = event.key()
        step = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        moves = {Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0),
                 Qt.Key.Key_Up: (0, -step), Qt.Key.Key_Down: (0, step)}
        if key == Qt.Key.Key_Space:
            self._space = True
            self._apply_cursor()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.apply_crop()
        elif key in moves and self.nudge(*moves[key]):
            pass
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space = False
            self._apply_cursor()
        super().keyReleaseEvent(event)

    def escape(self):
        """Cancela lo que esté en curso. False si no había nada."""
        if self._editor is not None:
            self.commit_text(False)
        elif self._crop is not None:
            self.cancel_crop()
        elif self.selected is not None:
            self.select(None)
        elif self.text_selection is not None:
            self.text_selection = None
            self._text_updated()
        elif self.text_boxes:
            self.text_boxes = []
            self.viewport().update()
        else:
            return False
        return True

    def zoom(self):
        """1.0 = un píxel de la imagen por píxel físico de pantalla."""
        return self.transform().m11() * self.devicePixelRatioF()

    def set_zoom(self, level):
        level = max(ZOOM_MIN, min(ZOOM_MAX, level))
        factor = level / self.zoom()
        self.scale(factor, factor)
        self._fit_mode = False
        self._after_zoom()

    def zoom_in(self):
        self.set_zoom(self.zoom() * ZOOM_STEP)

    def zoom_out(self):
        self.set_zoom(self.zoom() / ZOOM_STEP)

    def fit(self):
        self.commit_text()
        rect = self.scene().sceneRect()
        if rect.isEmpty():
            return
        view = self.viewport().size()
        real = 1.0 / self.devicePixelRatioF()
        scale = min((view.width() - 48) / rect.width(),
                    (view.height() - 48) / rect.height(), real)
        scale = max(scale, ZOOM_MIN * real)
        self.resetTransform()
        self.scale(scale, scale)
        self.centerOn(rect.center())
        self._fit_mode = True
        self._after_zoom()

    def _after_zoom(self):
        self._background.setTransformationMode(
            Qt.TransformationMode.FastTransformation if self.zoom() >= 2
            else Qt.TransformationMode.SmoothTransformation)
        self.zoom_changed.emit(self.zoom())

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if self._fit_mode and self.base is not None:
            self.fit()

    def wheelEvent(self, event):  # noqa: N802
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.commit_text()
            (self.zoom_in if event.angleDelta().y() > 0 else self.zoom_out)()
            event.accept()
        else:
            super().wheelEvent(event)

    # -- pintado -------------------------------------------------------
    def drawBackground(self, painter, rect):  # noqa: N802
        painter.fillRect(rect, theme.color("canvas"))

    def drawForeground(self, painter, rect):  # noqa: N802
        scale = self.transform().m11()
        accent = theme.color("accent")

        def cosmetic(color, width=1.5, style=Qt.PenStyle.SolidLine):
            pen = QPen(color, width, style)
            pen.setCosmetic(True)
            return pen

        def square(point):
            size = HANDLE_PX / scale
            painter.drawRect(QRectF(point.x() - size / 2, point.y() - size / 2,
                                    size, size))

        fill = QColor(accent)
        fill.setAlpha(60)
        for box in self.text_boxes:
            painter.setPen(cosmetic(accent, 1))
            painter.setBrush(fill)
            painter.drawRect(box)

        layer = self.text_layer() if self.tool == "textsel" else None
        if layer is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            hint = QColor(accent)
            hint.setAlpha(28)           # se ve qué se puede seleccionar
            painter.setBrush(hint)
            for line in layer.lines:
                painter.drawRoundedRect(line.rect, 2, 2)
            chosen = QColor(accent)
            chosen.setAlpha(105)
            painter.setBrush(chosen)
            for box in layer.rects(self.text_selection):
                painter.drawRect(box)

        if self.selected is not None and self._editor is None:
            painter.setPen(cosmetic(accent, 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            if not self.selected.handles() or self.selected.kind == "ellipse":
                painter.drawRect(self.selected.outline())
            painter.setPen(cosmetic(accent))
            painter.setBrush(QColor("#ffffff"))
            for handle in self.selected.handles():
                square(handle)

        if self._crop is not None:
            outside = QPainterPath()
            outside.addRect(self.scene().sceneRect())
            inside = QPainterPath()
            inside.addRect(self._crop)
            painter.fillPath(outside.subtracted(inside), QColor(0, 0, 0, 150))
            painter.setPen(cosmetic(QColor("#ffffff")))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(self._crop)
            painter.setBrush(QColor("#ffffff"))
            for handle in self._crop_handles():
                square(handle)

        if self._stroke:
            path = QPainterPath(QPointF(*self._stroke[0]))
            for p in self._stroke[1:]:
                path.lineTo(*p)
            if self.lasso:
                painter.setPen(cosmetic(accent, 2))
            else:
                trail = QColor(accent)
                trail.setAlpha(110)
                painter.setPen(QPen(trail, self.brush_size(), Qt.PenStyle.SolidLine,
                                    Qt.PenCapStyle.RoundCap,
                                    Qt.PenJoinStyle.RoundJoin))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(path)

        if self._region is not None:
            painter.setPen(cosmetic(accent, 2, Qt.PenStyle.DashLine))
            painter.setBrush(fill)
            painter.drawRect(self._region.normalized())
