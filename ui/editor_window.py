"""Ventana del editor."""

import importlib.util
import logging
from pathlib import Path

from PyQt6.QtCore import QMarginsF, QRectF, QSize, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import (
    QColor, QGuiApplication, QKeySequence, QPageSize, QPainter, QPdfWriter,
    QShortcut,
)
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QColorDialog, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QMainWindow, QMessageBox, QProgressBar, QPushButton, QSizePolicy,
    QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget,
)

from config import APP_NAME, IMAGE_EXTENSIONS, PALETTE
from core import imaging, lens, library, vision_engine
from ui import icons, smart_actions, tasks
from ui.canvas import Canvas
from ui.commands import ReplaceBase
from ui.items import Annotation
from ui.pin_window import PinWindow
from ui.qt_utils import to_qimage
from ui.side_panel import SidePanel
from ui.styles import DRAWING_TOOLS, remember, style_for
from ui.text_bar import TextBar
from ui.theme import theme
from ui.toast import toast

log = logging.getLogger(__name__)

# (id, icono, nombre, tecla, ayuda)
TOOLS = [
    ("select", "select", "Seleccionar", "V",
     "Clic para elegir un objeto; arrástralo o usa sus tiradores. Supr lo borra."),
    ("arrow", "arrow", "Flecha", "A", "Arrastra. Mayús: ángulos de 45°."),
    ("line", "line", "Línea", "L", "Arrastra. Mayús: ángulos de 45°."),
    ("rect", "rect", "Rectángulo", "R", "Arrastra. Mayús: cuadrado."),
    ("ellipse", "ellipse", "Elipse", "E", "Arrastra. Mayús: círculo."),
    ("pen", "pen", "Lápiz", "D", "Dibuja a mano alzada."),
    ("highlight", "highlight", "Resaltador", "H", "Arrastra sobre lo que quieras resaltar."),
    ("text", "text", "Texto", "T", "Clic para escribir. Enter confirma, Mayús+Enter salta."),
    ("step", "step", "Pasos", "N", "Cada clic añade el siguiente número."),
    None,
    ("pixelate", "pixelate", "Pixelar", "P", "Arrastra sobre datos sensibles."),
    ("blur", "blur", "Desenfocar", "B",
     "Arrastra sobre la zona. Para secretos, usa el bloque sólido."),
    ("redact", "redact", "Bloque sólido", "K", "Oculta por completo: la opción más segura."),
    ("erase", "erase", "Borrador mágico", "M", "Pinta sobre algo para hacerlo desaparecer."),
    ("crop", "crop", "Recortar", "C", "Arrastra el área y pulsa Enter."),
    None,
    ("eyedropper", "eyedropper", "Cuentagotas", "I", "Clic para tomar un color."),
    ("textsel", "scan", "Seleccionar texto", "O",
     "Arrastra sobre el texto. Doble clic: palabra. Ctrl+C copia, Ctrl+A todo."),
]
TOOL_INFO = {t[0]: t for t in TOOLS if t}


class EditorWindow(QMainWindow):
    open_path_requested = pyqtSignal(str)
    saved = pyqtSignal(str)

    def __init__(self, image, settings, source_path=None, persisted=True):
        super().__init__()
        self.settings = settings
        self.source_path = Path(source_path) if source_path else None
        self.save_path = None
        self.persisted = persisted     # False: se perdería al cerrar
        self._custom_color = None
        self.setAcceptDrops(True)
        self.setMinimumSize(980, 660)

        self.canvas = Canvas(image)
        self.canvas.setAcceptDrops(False)   # las imágenes soltadas las trata la ventana
        self._build_ui()
        self.text_bar = TextBar(self.canvas, self, settings)
        self._build_shortcuts()
        self._connect()
        self._resize_to_image()
        self.select_tool("arrow")
        self._update_title()

    # -- construcción --------------------------------------------------
    def _tool_button(self, icon_name, tooltip, slot=None, text=""):
        button = QToolButton()
        button.setIcon(icons.icon(icon_name))
        button.setIconSize(QSize(20, 20))
        button.setToolTip(tooltip)
        button.setAccessibleName(tooltip)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setProperty("iconName", icon_name)
        if text:
            button.setText(" " + text)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        if slot:
            button.clicked.connect(lambda _=False: slot())
        return button

    @staticmethod
    def _bar(name, height=None):
        frame = QFrame()
        frame.setObjectName(name)
        if height:
            frame.setFixedHeight(height)
        return frame

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_top_bar())
        root.addWidget(self._build_options_bar())

        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self._build_rail())
        body.addWidget(self.canvas, 1)
        self.side = SidePanel(self.settings)
        body.addWidget(self.side)
        root.addLayout(body, 1)

        status = self.statusBar()
        self.hint = QLabel()
        status.addWidget(self.hint, 1)
        self.busy = QProgressBar()
        self.busy.setRange(0, 0)
        self.busy.setFixedSize(120, 6)
        self.busy.setTextVisible(False)
        self.busy.hide()
        status.addPermanentWidget(self.busy)
        self.position_label = QLabel()
        self.size_label = QLabel()
        status.addPermanentWidget(self.position_label)
        status.addPermanentWidget(self.size_label)

    def _build_top_bar(self):
        bar = self._bar("bar", 54)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(4)
        self.undo_button = self._tool_button(
            "undo", "Deshacer (Ctrl+Z)", self.canvas.undo_stack.undo)
        self.redo_button = self._tool_button(
            "redo", "Rehacer (Ctrl+Y)", self.canvas.undo_stack.redo)
        layout.addWidget(self.undo_button)
        layout.addWidget(self.redo_button)
        layout.addSpacing(14)
        layout.addWidget(self._tool_button(
            "zoom_out", "Alejar (Ctrl+−)", self.canvas.zoom_out))
        self.zoom_button = QPushButton("100%")
        self.zoom_button.setFixedWidth(68)
        self.zoom_button.setToolTip("Ver a tamaño real (Ctrl+1)")
        self.zoom_button.clicked.connect(lambda _=False: self.canvas.set_zoom(1.0))
        layout.addWidget(self.zoom_button)
        layout.addWidget(self._tool_button(
            "zoom_in", "Acercar (Ctrl++)", self.canvas.zoom_in))
        layout.addWidget(self._tool_button(
            "fit", "Ajustar a la ventana (Ctrl+0)", self.canvas.fit))
        layout.addStretch()

        self.text_button = self._tool_button(
            "scan", "Seleccionar el texto de la imagen (Ctrl+T)",
            self.run_ocr, "Texto")
        self.analyze_button = self._tool_button(
            "wand", "Analizar: leer códigos QR", self.run_analysis)
        self.background_button = self._tool_button(
            "wand", "Sustituir el fondo por blanco (requiere rembg)",
            self.remove_background, "Quitar fondo")
        lens_button = self._tool_button(
            "lens", "Buscar en Google Lens (Ctrl+L): envía la imagen a Google",
            self.search_lens)
        translate_button = self._tool_button(
            "text", "Traducir sobre la imagen (Ctrl+Shift+T); repite para ver el original",
            self.translate_image, "Traducir")
        censor_button = self._tool_button(
            "redact", "Tapar correos, teléfonos, tarjetas y claves (Ctrl+H)",
            self.censor_data, "Censurar")
        for button in (self.text_button, translate_button, censor_button,
                       lens_button, self.analyze_button,
                       self.background_button):
            layout.addWidget(button)
        # Sin rembg (opcional, y ausente en el .exe) el botón solo daría error.
        self.background_button.setVisible(all(
            importlib.util.find_spec(name) for name in ("rembg", "onnxruntime")))
        layout.addSpacing(14)
        layout.addWidget(self._tool_button("pin", "Fijar en pantalla", self.pin))
        layout.addWidget(self._tool_button(
            "export", "Guardar como… (Ctrl+Shift+S)", self.save_as))
        layout.addWidget(self._tool_button("save", "Guardar (Ctrl+S)", self.save))
        copy = QPushButton("  Copiar")
        copy.setObjectName("primary")
        copy.setIcon(icons.icon("copy", "#ffffff"))
        copy.setToolTip("Copiar imagen (Ctrl+C)")
        copy.clicked.connect(lambda _=False: self.copy_image())
        layout.addWidget(copy)
        return bar

    def _build_rail(self):
        rail = self._bar("rail")
        rail.setFixedWidth(52)
        layout = QVBoxLayout(rail)
        layout.setContentsMargins(7, 8, 7, 8)
        layout.setSpacing(1)
        group = QButtonGroup(self)
        self.tool_buttons = {}
        for entry in TOOLS:
            if entry is None:
                line = QFrame()
                line.setFrameShape(QFrame.Shape.HLine)
                layout.addSpacing(3)
                layout.addWidget(line)
                layout.addSpacing(3)
                continue
            tool, icon_name, name, key, _help = entry
            button = self._tool_button(
                icon_name, f"{name} ({key})",
                lambda t=tool: self.select_tool(t))
            button.setCheckable(True)
            button.setFixedSize(37, 30)
            group.addButton(button)
            self.tool_buttons[tool] = button
            layout.addWidget(button)
        layout.addStretch()
        return rail

    def _build_options_bar(self):
        bar = self._bar("bar", 46)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(6)

        def group(*widgets):
            holder = QWidget()
            holder.setSizePolicy(QSizePolicy.Policy.Maximum,
                                 QSizePolicy.Policy.Preferred)
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 14, 0)
            row.setSpacing(6)
            for widget in widgets:
                row.addWidget(widget)
            layout.addWidget(holder)
            return holder

        self.swatches = {}
        for color in PALETTE + ["custom"]:
            swatch = QPushButton("+" if color == "custom" else "")
            swatch.setFixedSize(22, 22)
            swatch.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            swatch.setAccessibleName(f"Color {color}")
            swatch.setToolTip("Otro color…" if color == "custom" else color)
            swatch.clicked.connect(lambda _=False, c=color: self._choose_color(c))
            self.swatches[color] = swatch
        self.color_group = group(*self.swatches.values())

        self.width_label = QLabel("Grosor")
        self.width_slider = QSlider(Qt.Orientation.Horizontal)
        self.width_slider.setRange(1, 20)
        self.width_slider.setFixedWidth(120)
        self.width_slider.setValue(self.canvas.style["width"])
        self.width_group = group(self.width_label, self.width_slider)

        self.font_spin = QSpinBox()
        self.font_spin.setRange(8, 160)
        self.font_spin.setSuffix(" px")
        self.font_spin.setValue(self.canvas.style["font_size"])
        self.font_group = group(QLabel("Tamaño"), self.font_spin)

        self.fill_check = QCheckBox("Relleno")
        self.fill_group = group(self.fill_check)
        self.lasso_check = QCheckBox("Modo lazo")
        self.lasso_group = group(self.lasso_check)

        apply_button = QPushButton("Aplicar recorte")
        apply_button.setObjectName("primary")
        apply_button.clicked.connect(lambda _=False: self.canvas.apply_crop())
        cancel_button = QPushButton("Cancelar")
        cancel_button.clicked.connect(lambda _=False: self.canvas.cancel_crop())
        self.crop_group = group(apply_button, cancel_button)
        self.crop_group.hide()

        layout.addStretch()
        self.selection_group = group(
            self._tool_button("copy", "Duplicar (Ctrl+D)",
                              self.canvas.duplicate_selected, "Duplicar"),
            self._tool_button("trash", "Eliminar (Supr)",
                              self.canvas.delete_selected, "Eliminar"))
        return bar

    def _build_shortcuts(self):
        def bind(sequence, slot):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(slot)

        for entry in TOOLS:
            if entry:
                bind(entry[3], lambda t=entry[0]: self.select_tool(t))
        bind("Ctrl+Z", self.canvas.undo_stack.undo)
        bind("Ctrl+Y", self.canvas.undo_stack.redo)
        bind("Ctrl+Shift+Z", self.canvas.undo_stack.redo)
        bind("Ctrl+S", self.save)
        bind("Ctrl+Shift+S", self.save_as)
        bind("Ctrl+C", self._copy_shortcut)
        bind("Ctrl+A", self.canvas.select_all_text)
        bind("Ctrl+D", self.canvas.duplicate_selected)
        bind("Ctrl+T", self.run_ocr)
        bind("Ctrl+Shift+T", self.translate_image)
        bind("Ctrl+H", self.censor_data)
        bind("Ctrl+L", self.search_lens)
        bind("Del", self.canvas.delete_selected)
        bind("Backspace", self.canvas.delete_selected)
        bind("Ctrl++", self.canvas.zoom_in)
        bind("Ctrl+=", self.canvas.zoom_in)
        bind("Ctrl+-", self.canvas.zoom_out)
        bind("Ctrl+0", self.canvas.fit)
        bind("Ctrl+1", lambda: self.canvas.set_zoom(1.0))
        bind("Ctrl+W", self.close)
        bind("Esc", self._escape)

    def _connect(self):
        canvas = self.canvas
        canvas.zoom_changed.connect(
            lambda z: self.zoom_button.setText(f"{z * 100:.0f}%"))
        canvas.cursor_moved.connect(self._show_position)
        canvas.selection_changed.connect(lambda _: self._sync_options())
        canvas.color_picked.connect(self._picked)
        canvas.text_needed.connect(self._read_text)
        canvas.zoom_changed.connect(lambda _: self.text_bar.refresh())
        for scroll in (canvas.horizontalScrollBar(), canvas.verticalScrollBar()):
            scroll.valueChanged.connect(lambda _: self.text_bar.refresh())
        canvas.crop_pending.connect(self.crop_group.setVisible)
        canvas.undo_stack.indexChanged.connect(lambda _: self._history_changed())
        canvas.undo_stack.cleanChanged.connect(lambda _: self._update_title())
        self.width_slider.valueChanged.connect(self._set_width)
        self.font_spin.valueChanged.connect(self._set_font_size)
        self.fill_check.toggled.connect(self._set_filled)
        self.lasso_check.toggled.connect(
            lambda on: setattr(canvas, "lasso", on))
        self.side.message.connect(lambda text, error: toast(self, text, error))
        theme.changed.connect(self._refresh_theme)
        self._history_changed()

    def _refresh_theme(self):
        for button in self.findChildren(QToolButton):
            name = button.property("iconName")
            if name:
                button.setIcon(icons.icon(name))
        self._sync_options()
        self.canvas.viewport().update()

    def _resize_to_image(self):
        screen = QGuiApplication.primaryScreen().availableGeometry()
        ratio = self.devicePixelRatioF()
        h, w = self.canvas.base.shape[:2]
        width = max(1100, int(w / ratio) + 150)
        height = max(700, int(h / ratio) + 210)
        self.resize(min(width, int(screen.width() * 0.92)),
                    min(height, int(screen.height() * 0.92)))
        frame = self.frameGeometry()
        frame.moveCenter(screen.center())
        self.move(frame.topLeft())

    # -- opciones ------------------------------------------------------
    def select_tool(self, tool):
        self.canvas.set_tool(tool)          # confirma el texto con su estilo
        self.canvas.style.update(style_for(self.settings, tool))
        self.tool_buttons[tool].setChecked(True)
        self.hint.setText(TOOL_INFO[tool][4])
        self._sync_options()

    def _sync_options(self):
        """Muestra solo los controles que aplican a la herramienta o selección."""
        item = self.canvas.selected
        kind = item.kind if item else self.canvas.tool
        values = {**self.canvas.style, **(item.data if item else {})}
        self.color_group.setVisible(kind in (
            "arrow", "line", "rect", "ellipse", "pen", "highlight", "text",
            "step", "redact", "eyedropper"))
        self.width_group.setVisible(kind in (
            "arrow", "line", "rect", "ellipse", "pen", "step", "blur",
            "pixelate", "erase"))
        self.width_label.setText(
            "Intensidad" if kind in ("blur", "pixelate")
            else "Pincel" if kind == "erase"
            else "Tamaño" if kind == "step" else "Grosor")
        self.font_group.setVisible(kind == "text")
        self.fill_group.setVisible(kind in ("rect", "ellipse", "text"))
        self.fill_check.setText("Fondo" if kind == "text" else "Relleno")
        self.lasso_group.setVisible(kind == "erase")
        self.selection_group.setVisible(item is not None)
        for widget, value in ((self.width_slider, values["width"]),
                              (self.font_spin, values["font_size"])):
            widget.blockSignals(True)
            widget.setValue(value)
            widget.blockSignals(False)
        self.fill_check.blockSignals(True)
        self.fill_check.setChecked(values["filled"])
        self.fill_check.blockSignals(False)
        self._paint_swatches(values["color"])

    def _paint_swatches(self, current):
        current = current.lower()
        border = theme.color("border").name()
        text = theme.color("text").name()
        for color, swatch in self.swatches.items():
            if color == "custom":
                custom = current not in PALETTE
                fill = current if custom else "transparent"
                active = custom
            else:
                fill, active = color, color == current
            ring = f"3px solid {text}" if active else f"1px solid {border}"
            swatch.setStyleSheet(
                f"QPushButton {{ background: {fill}; border: {ring};"
                " border-radius: 11px; padding: 0; }")

    def _choose_color(self, color):
        if color == "custom":
            chosen = QColorDialog.getColor(
                QColor(self.canvas.style["color"]), self, "Elegir color")
            if not chosen.isValid():
                return
            color = chosen.name()
        self._set_style(color=color)
        self._paint_swatches(color)

    def _set_style(self, **changes):
        """Aplica el cambio y lo recuerda solo para esa clase de objeto."""
        item = self.canvas.selected
        kind = item.kind if item else self.canvas.tool
        tools = DRAWING_TOOLS if kind == "eyedropper" else (kind,)
        remember(self.settings, tools, **changes)
        self.canvas.apply_style(**changes)

    def _picked(self, color):
        remember(self.settings, DRAWING_TOOLS, color=color)
        self.canvas.style["color"] = color
        QGuiApplication.clipboard().setText(color)
        self._paint_swatches(color)
        toast(self, f"Color {color} seleccionado y copiado")

    def _set_width(self, value):
        self._set_style(width=value)

    def _set_font_size(self, value):
        self._set_style(font_size=value)

    def _set_filled(self, on):
        self._set_style(filled=on)

    def _show_position(self, x, y):
        h, w = self.canvas.base.shape[:2]
        self.position_label.setText(
            f"{x}, {y}" if 0 <= x < w and 0 <= y < h else "")

    def _history_changed(self):
        stack = self.canvas.undo_stack
        self.undo_button.setEnabled(stack.canUndo())
        self.redo_button.setEnabled(stack.canRedo())
        h, w = self.canvas.base.shape[:2]
        self.size_label.setText(f"{w} × {h} px")

    def _update_title(self):
        path = self.save_path or self.source_path
        name = path.name if path else "Sin guardar"
        self.setWindowTitle(f"{name}[*] — {APP_NAME}")
        self.setWindowModified(self.has_unsaved_changes())

    def _escape(self):
        if self.canvas.escape():
            return
        if self.side.isVisible():
            self.side.hide()
        else:
            self.close()

    # -- archivo -------------------------------------------------------
    def has_unsaved_changes(self):
        return not self.persisted or not self.canvas.undo_stack.isClean()

    def _mark_delivered(self):
        self.persisted = True
        self.canvas.undo_stack.setClean()
        self._update_title()

    def _still_working(self):
        """True (y avisa) si la traducción o la censura no han terminado."""
        if self.canvas.busy:
            toast(self, "Espera a que termine la operación en curso")
        return self.canvas.busy

    def copy_image(self):
        if self._still_working():
            return
        QGuiApplication.clipboard().setImage(to_qimage(self.canvas.render_image()))
        self._mark_delivered()
        if self.settings.get("close_after_copy"):
            self.close()
        else:
            toast(self, "Imagen copiada al portapapeles")

    def save(self):
        """Guarda una copia editada; la captura original se conserva."""
        self.canvas.commit_text()
        if (self.save_path is None and self.source_path is not None
                and not self.has_unsaved_changes()):
            toast(self, f"Ya está guardada: {self.source_path.name}")
            return True
        path = self.save_path or library.edited_path(
            self.source_path, self.settings.save_dir)
        return self._write(path)

    def save_as(self):
        suggestion = library.edited_path(self.source_path, self.settings.save_dir)
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar como", str(suggestion),
            "PNG (*.png);;JPEG (*.jpg);;WebP (*.webp);;PDF (*.pdf)")
        return self._write(Path(path)) if path else False

    def _write(self, path):
        if self._still_working():
            return False
        try:
            if path.suffix.lower() == ".pdf":
                self._write_pdf(path)
            else:
                path = library.write_image(path, self.canvas.render_image())
                self.save_path = path
        except OSError as exc:
            log.exception("No se pudo guardar %s", path)
            toast(self, f"No se pudo guardar: {exc}", error=True)
            return False
        self._mark_delivered()
        self.saved.emit(str(path))
        toast(self, f"Guardado: {path.name}")
        return True

    def _write_pdf(self, path):
        image = to_qimage(self.canvas.render_image())
        with open(path, "wb"):      # falla aquí si no se puede escribir
            pass
        writer = QPdfWriter(str(path))
        writer.setResolution(96)
        writer.setPageMargins(QMarginsF(0, 0, 0, 0))
        writer.setPageSize(QPageSize(
            QSizeF(image.width() * 72 / 96, image.height() * 72 / 96),
            QPageSize.Unit.Point, "", QPageSize.SizeMatchPolicy.ExactMatch))
        painter = QPainter(writer)
        painter.drawImage(QRectF(0, 0, writer.width(), writer.height()), image)
        painter.end()

    def pin(self):
        if self._still_working():
            return
        PinWindow(self.canvas.render_image()).show()

    def confirm_close(self):
        """True si se puede cerrar sin perder trabajo (preguntando si hace falta)."""
        self.canvas.commit_text()
        if not self.has_unsaved_changes():
            return True
        self.showNormal()
        self.activateWindow()
        buttons = QMessageBox.StandardButton
        answer = QMessageBox.question(
            self, "Cambios sin guardar", "¿Guardar los cambios antes de cerrar?",
            buttons.Save | buttons.Discard | buttons.Cancel, buttons.Save)
        if answer == buttons.Save:
            return self.save()
        if answer == buttons.Discard:
            self._mark_delivered()
            return True
        return False

    def closeEvent(self, event):  # noqa: N802
        if self.confirm_close():
            # La pila emite al destruirse, cuando la ventana ya no existe.
            self.canvas.undo_stack.blockSignals(True)
            event.accept()
        else:
            event.ignore()

    # -- texto, análisis y fondo ---------------------------------------
    def _start(self, button, work, done):
        button.setEnabled(False)
        self.busy.show()

        def finished(result, error):
            button.setEnabled(True)
            self.busy.hide()
            if error:
                toast(self, error, error=True)
            else:
                done(result)

        tasks.run(self, work, finished)

    def run_ocr(self):
        self.select_tool("textsel")

    def _read_text(self):
        smart_actions.read_text(self.canvas, self.settings, self._notify)

    def _copy_shortcut(self):
        if self.canvas.tool == "textsel" and self.canvas.selected_text():
            self.text_bar.copy()
        else:
            self.copy_image()

    def _notify(self, message, error=False, duration=2600):
        toast(self, message, error, duration)

    def translate_image(self):
        def translated():           # la barra muestra la herramienta activa
            if self.canvas.tool == "textsel":
                self.tool_buttons["textsel"].setChecked(True)
                self.hint.setText(TOOL_INFO["textsel"][4])
                self._sync_options()

        smart_actions.toggle_translation(
            self.canvas, self.settings, self._notify, translated)

    def censor_data(self):
        smart_actions.censor_sensitive(self.canvas, self.settings, self._notify)

    def search_lens(self):
        if self._still_working():
            return
        try:
            lens.search(self.canvas.render_image())
        except (RuntimeError, OSError) as exc:
            toast(self, str(exc), error=True)

    def add_annotations(self, items):
        """Recupera como objetos lo anotado sobre la captura (ya está guardado)."""
        for kind, data in items:
            self.canvas.attach(Annotation(kind, data, self.canvas.source))

    def run_analysis(self):
        image, version = self.canvas.censored_image(), self.canvas.base_version
        use_ai = vision_engine.available()

        def work():
            codes = imaging.read_qr(image)
            return codes, vision_engine.analyze(image) if use_ai else {}

        def done(result):
            codes, vision = result
            if version == self.canvas.base_version:
                self.canvas.text_boxes = [
                    QRectF(*box) for _, _, box in vision.get("objects", [])]
                self.canvas.viewport().update()
            note = "" if use_ai else (
                "Para reconocer objetos instala requirements-vision.txt.")
            self.side.show_analysis(codes, vision, note)

        self._start(self.analyze_button, work, done)

    def remove_background(self):
        image, version = self.canvas.base.copy(), self.canvas.base_version

        def done(result):
            if version != self.canvas.base_version:
                toast(self, "La imagen cambió; vuelve a intentarlo", error=True)
                return
            self.canvas.undo_stack.push(
                ReplaceBase(self.canvas, result, text="Quitar fondo"))
            toast(self, "Fondo sustituido por blanco")

        self._start(self.background_button,
                    lambda: imaging.remove_background(image), done)

    # -- arrastrar y soltar --------------------------------------------
    @staticmethod
    def _dropped(event):
        return [u.toLocalFile() for u in event.mimeData().urls()
                if u.isLocalFile()
                and Path(u.toLocalFile()).suffix.lower() in IMAGE_EXTENSIONS]

    def dragEnterEvent(self, event):  # noqa: N802
        if self._dropped(event):
            event.acceptProposedAction()

    def dropEvent(self, event):  # noqa: N802
        for path in self._dropped(event):
            self.open_path_requested.emit(path)
