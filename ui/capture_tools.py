"""Herramientas sobre la propia captura: anotar, seleccionar texto y actuar sin ventanas.

Cada overlay tiene una instancia. El lienzo del editor se incrusta encima de la
región, así que lo que se ve es exactamente lo que se copia.
"""

from PyQt6.QtCore import QObject, QRect, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame, QGraphicsView, QHBoxLayout, QPushButton, QToolButton, QVBoxLayout,
)

from config import PALETTE
from core import capture
from ui import icons, smart_actions
from ui.canvas import Canvas
from ui.styles import remember, style_for
from ui.text_bar import TextBar
from ui.toast import toast

# (herramienta, icono, nombre, tecla)
RAIL = [
    ("select", "select", "Mover objetos", "V"), ("arrow", "arrow", "Flecha", "A"),
    ("line", "line", "Línea", "L"), ("rect", "rect", "Rectángulo", "R"),
    ("ellipse", "ellipse", "Elipse", "E"), ("pen", "pen", "Lápiz", "D"),
    ("highlight", "highlight", "Resaltador", "H"), ("text", "text", "Texto", "T"),
    ("step", "step", "Pasos", "N"), ("pixelate", "pixelate", "Pixelar", "P"),
    ("redact", "redact", "Bloque sólido", "K"),
]
TOOL_KEYS = {getattr(Qt.Key, f"Key_{key}"): tool for tool, _, _, key in RAIL}
ACTIONS = [
    ("copy", "Copiar", "Copiar (Ctrl+C)"),
    ("save", "Guardar", "Guardar (Ctrl+S)"),
    ("pin", "Fijar", "Fijar en pantalla (F)"),
    ("text", "Leer texto", "Seleccionar el texto sobre la imagen (Ctrl+T)"),
    ("translate", "Traducir", "Traducir sobre la imagen (Ctrl+Shift+T)"),
    ("censor", "Censurar", "Tapar correos, teléfonos, tarjetas y claves (Ctrl+H)"),
    ("lens", "Lens", "Buscar la imagen: la envía a Google (Ctrl+L)"),
    ("edit", "Editar", "Abrir en el editor (Ctrl+E)"),
    ("cancel", "✕", "Cancelar (Esc)"),
]
STYLE = (
    "QFrame#capturebar { background: #14161c; border: 1px solid #323743;"
    " border-radius: 10px; }"
    "QPushButton, QToolButton { background: transparent; color: white;"
    " border: 1px solid transparent; border-radius: 6px; padding: 6px 7px; }"
    "QToolButton { padding: 5px; }"
    "QPushButton:hover, QToolButton:hover { background: #2f3440; }"
    "QToolButton:checked { background: #5b8cff; }")


class Bar(QFrame):
    """Barra flotante del overlay."""

    def __init__(self, parent, vertical=False):
        super().__init__(parent)
        self.setObjectName("capturebar")
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setStyleSheet(STYLE)
        self.row = (QVBoxLayout if vertical else QHBoxLayout)(self)
        self.row.setContentsMargins(4, 4, 4, 4)
        self.row.setSpacing(1)
        self.hide()

    def mousePressEvent(self, event):  # noqa: N802
        event.accept()      # un clic en el margen no inicia otra selección


class InlineCanvas(Canvas):
    """Lienzo sin márgenes ni zoom: ocupa justo la región capturada."""

    wheeled = pyqtSignal(int)

    def __init__(self, image, parent):
        super().__init__(image, parent)
        off = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        self.setHorizontalScrollBarPolicy(off)
        self.setVerticalScrollBarPolicy(off)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setStyleSheet("border: none;")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def fit(self):
        self.commit_text()
        rect, view = self.scene().sceneRect(), self.viewport().size()
        if rect.isEmpty() or view.isEmpty():
            return
        self.resetTransform()
        self.scale(view.width() / rect.width(), view.height() / rect.height())
        self._fit_mode = True
        self._after_zoom()

    def keyPressEvent(self, event):  # noqa: N802
        event.ignore()          # los atajos los resuelve el overlay

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
        else:
            event.ignore()

    def wheelEvent(self, event):  # noqa: N802
        self.wheeled.emit(1 if event.angleDelta().y() > 0 else -1)
        event.accept()


class CaptureTools(QObject):
    def __init__(self, overlay):
        super().__init__(overlay)
        self.overlay = overlay
        self.session = overlay.session
        self.settings = self.session.settings
        self.canvas = None
        self.text_bar = None
        self._discard_armed = False
        self.actions = self._build_actions()
        self.rail = self._build_rail()
        self.colors = self._build_colors()

    # -- construcción --------------------------------------------------
    def _build_actions(self):
        bar = Bar(self.overlay)
        self.action_buttons = {}
        for action, text, tip in ACTIONS:
            button = QPushButton(text)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setToolTip(tip)
            button.clicked.connect(lambda _=False, a=action: self.run(a))
            self.action_buttons[action] = button
            bar.row.addWidget(button)
        return bar

    def _rail_button(self, tooltip, slot, icon_name=None):
        button = QToolButton()
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setToolTip(tooltip)
        button.setFixedSize(32, 30)
        if icon_name:
            button.setIcon(icons.icon(icon_name, "#ffffff"))
        button.clicked.connect(lambda _=False: slot())
        return button

    def _build_rail(self):
        bar = Bar(self.overlay, vertical=True)
        self.tool_buttons = {}
        for tool, icon_name, name, key in RAIL:
            button = self._rail_button(
                f"{name} ({key}) · rueda: grosor",
                lambda t=tool: self.select_tool(t), icon_name)
            button.setCheckable(True)
            self.tool_buttons[tool] = button
            bar.row.addWidget(button)
        self.color_button = self._rail_button("Color", self._toggle_colors)
        bar.row.addWidget(self.color_button)
        bar.row.addWidget(self._rail_button("Deshacer (Ctrl+Z)", self.undo, "undo"))
        self._paint_color(PALETTE[0])
        return bar

    def _build_colors(self):
        bar = Bar(self.overlay)
        for color in PALETTE:
            button = self._rail_button(color, lambda c=color: self.set_color(c))
            button.setStyleSheet(
                f"QToolButton {{ background: {color}; border: 1px solid #888;"
                " border-radius: 11px; }")
            button.setFixedSize(22, 22)
            bar.row.addWidget(button)
        return bar

    def _paint_color(self, color):
        self.color_button.setStyleSheet(
            f"QToolButton {{ background: {color}; border: 2px solid #ffffff;"
            " border-radius: 8px; }")

    # -- estado --------------------------------------------------------
    def locked(self):
        """Con anotaciones o texto abiertos la región ya no se mueve."""
        return self.canvas is not None

    def can_annotate(self):
        region = self.session.region
        return (self.settings is not None and region is not None
                and self.overlay.monitor.contains(region))

    def annotations(self):
        return self.canvas.items_list if self.canvas else []

    def modified(self):
        """Hay algo anotado, censurado o traducido sobre la captura."""
        return bool(self.canvas) and (
            bool(self.canvas.items_list)
            or smart_actions.is_translated(self.canvas))

    def image(self):
        """Lo que puede leer el OCR: la región con las censuras aplicadas."""
        if self.canvas:
            return self.canvas.censored_image()
        r = self.session.region
        return capture.crop(self.session.image, r.x(), r.y(),
                            r.x() + r.width(), r.y() + r.height())

    # -- anotar --------------------------------------------------------
    def _create_canvas(self):
        image = self.image()
        self.canvas = InlineCanvas(image, self.overlay)
        self.canvas.setGeometry(
            self.overlay.to_local(self.session.region).toAlignedRect())
        self.canvas.wheeled.connect(self.change_width)
        self.canvas.text_needed.connect(self._read)
        self.text_bar = TextBar(self.canvas, self.overlay, self.settings,
                                self._changed)
        self.canvas.show()
        ready = self.session.ready_text()
        if ready is not None:
            self.canvas.remember_text(self.canvas.base, ready)
        for bar in (self.rail, self.actions, self.colors):
            bar.raise_()

    def select_tool(self, tool):
        if not self.can_annotate():
            return
        if self.canvas is None:
            self._create_canvas()
        self.canvas.set_tool(tool)
        self.canvas.style.update(style_for(self.settings, tool))
        for name, button in self.tool_buttons.items():
            button.setChecked(name == tool)
        self._paint_color(self.canvas.style["color"])
        self.colors.hide()
        self._discard_armed = False
        self.overlay.refresh()

    def select_text(self, point):
        """Empieza a seleccionar desde `point` (píxeles de la región)."""
        if not self.can_annotate():
            return False
        self.select_tool("textsel")
        self.canvas.press(point)
        return True

    def _toggle_colors(self):
        self.colors.setVisible(self.colors.isHidden())
        self.place()

    def _style_kind(self):
        item = self.canvas.selected
        return item.kind if item else self.canvas.tool

    def set_color(self, color):
        self.colors.hide()
        if self.canvas is None:
            self.select_tool("arrow")
        if self.canvas is None:
            return
        remember(self.settings, (self._style_kind(),), color=color)
        self.canvas.apply_style(color=color)
        self._paint_color(color)

    def change_width(self, step):
        if self.canvas is None:
            return
        kind = self._style_kind()
        item = self.canvas.selected
        key, delta, low, high = (("font_size", 2 * step, 8, 160)
                                 if kind == "text" else ("width", step, 1, 20))
        current = (item.data if item else self.canvas.style)[key]
        value = max(low, min(high, current + delta))
        remember(self.settings, (kind,), **{key: value})
        self.canvas.apply_style(**{key: value})
        label = "Tamaño" if kind == "text" else "Grosor"
        toast(self.overlay, f"{label} {value}", duration=900)

    def undo(self):
        if self.canvas:
            self.canvas.undo_stack.undo()
            self._changed()

    def redo(self):
        if self.canvas:
            self.canvas.undo_stack.redo()
            self._changed()

    def _drop_canvas(self):
        canvas, self.canvas = self.canvas, None
        canvas.undo_stack.blockSignals(True)
        if canvas.busy or canvas.reading:   # su resultado ya no llegará: quitar el aviso
            previous = getattr(self.overlay, "_toast", None)
            if previous is not None:
                previous.hide()
        canvas.hide()
        canvas.deleteLater()
        self.text_bar.hide()
        self.text_bar.deleteLater()
        self.text_bar = None
        for button in self.tool_buttons.values():
            button.setChecked(False)
        self.action_buttons["translate"].setText("Traducir")
        self._discard_armed = False

    def escape(self):
        """Deshace un nivel. False si ya no queda nada propio que cerrar."""
        if not self.colors.isHidden():
            self.colors.hide()
        elif self.canvas is None:
            return False
        elif self.canvas.busy:
            self._drop_canvas()
        elif self.canvas.escape():
            pass
        elif self.canvas.tool != "select":
            self.select_tool("select")
        elif self.modified() and not self._discard_armed:
            self._discard_armed = True
            toast(self.overlay, "Pulsa Esc otra vez para descartar los cambios")
        else:
            self._drop_canvas()
        self.overlay.refresh()
        return True

    # -- acciones ------------------------------------------------------
    def run(self, action):
        if action == "text":
            self.read_text()
        elif action == "translate":
            self.translate()
        elif action == "censor":
            self.censor()
        else:
            self.session.choose(action)

    def _notify(self, message, error=False, duration=2600):
        toast(self.overlay, message, error, duration)

    def wait_notice(self):
        self._notify("Espera a que termine (Esc lo cancela)")

    def _ensure_canvas(self):
        if self.canvas is None:
            self.select_tool("select")
        return self.canvas is not None

    def _changed(self):
        self.action_buttons["translate"].setText(
            "Original" if self.canvas and smart_actions.is_translated(self.canvas)
            else "Traducir")
        self.place()

    def translate(self):
        """Sobre la imagen; repetir vuelve al original."""
        if self._ensure_canvas():
            smart_actions.toggle_translation(
                self.canvas, self.settings, self._notify, self._changed)
        else:
            self._notify("Para traducir aquí la región debe caber en un monitor;"
                         " usa Editar", error=True)

    def censor(self):
        if self._ensure_canvas():
            smart_actions.censor_sensitive(
                self.canvas, self.settings, self._notify, self._changed)
        else:
            self._notify("Para censurar aquí la región debe caber en un monitor",
                         error=True)

    def read_text(self):
        """El texto pasa a ser seleccionable sobre la propia captura."""
        if self.settings is None:
            return
        if self.can_annotate():
            self.select_tool("textsel")
        else:
            self._notify("Para leer texto aquí la región debe caber en un monitor;"
                         " usa Editar", error=True)

    def _read(self):
        smart_actions.read_text(
            self.canvas, self.settings, self._notify, self._changed)

    def copy_text(self):
        """Ctrl+C con texto seleccionado copia el texto, no la imagen."""
        if not (self.canvas and self.canvas.tool == "textsel"
                and self.canvas.selected_text()):
            return False
        self.text_bar.copy()
        return True

    # -- colocación ----------------------------------------------------
    def place(self):
        """Acciones debajo, herramientas al lado; nada fuera de la pantalla."""
        session, overlay = self.session, self.overlay
        region = session.region
        if region is None or session.dragging_region():
            for widget in (self.actions, self.rail, self.colors):
                widget.hide()
            return

        def area(monitor):
            common = region & monitor
            return common.width() * common.height() if not common.isEmpty() else 0

        owner = session.monitor_at(region.bottomRight())
        if not area(owner):
            owner = max(session.monitors, key=area)
        if owner != overlay.monitor:
            self.actions.hide()
            self.rail.hide()
            return

        local = overlay.to_local(region).toAlignedRect()
        width, height = overlay.width(), overlay.height()

        def put(widget, x, y):
            size = widget.sizeHint()
            x = int(max(6, min(x, width - size.width() - 6)))
            y = int(max(6, min(y, height - size.height() - 6)))
            widget.setGeometry(x, y, size.width(), size.height())
            widget.show()
            return QRect(x, y, size.width(), size.height())

        size = self.actions.sizeHint()
        y = local.bottom() + 10
        if y + size.height() > height - 6:                 # sin sitio debajo
            y = local.top() - size.height() - 40
        if y < 6:                                          # ni encima: dentro
            y = min(local.bottom(), height) - size.height() - 10
        actions = put(self.actions, min(local.right(), width) - size.width(), y)

        rail = None
        if self.can_annotate():
            size = self.rail.sizeHint()
            x = local.right() + 10
            if x + size.width() > width - 6:
                x = local.left() - size.width() - 10
            if x < 6:
                x = local.right() - size.width() - 10
            y = local.top()
            box = QRect(x, max(6, min(y, height - size.height() - 6)),
                        size.width(), size.height())
            if box.intersects(actions):
                y = actions.top() - size.height() - 8
            rail = put(self.rail, x, y)
            if not self.colors.isHidden():
                button = self.color_button.geometry().translated(rail.topLeft())
                size = self.colors.sizeHint()
                x = rail.left() - size.width() - 6
                put(self.colors, x if x >= 6 else rail.right() + 6, button.top())
        else:
            self.rail.hide()
            self.colors.hide()

        if self.text_bar is not None:
            self.text_bar.refresh()
