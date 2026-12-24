"""
Editor Toolbar
Drawing tools, text/eraser/OCR/lens controls and general actions.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QButtonGroup, QColorDialog, QComboBox, QFrame, QHBoxLayout, QLabel,
    QPushButton, QSlider, QSpinBox, QVBoxLayout, QWidget,
)

from config import (
    AVAILABLE_FONTS,
    DEFAULT_COLOR,
    DEFAULT_FONT,
    DEFAULT_FONT_SIZE,
    DEFAULT_OCR_LANG,
    DEFAULT_PEN_WIDTH,
    DEFAULT_TRANSLATION_TARGET,
    ERASER_BRUSH_SIZE,
    MAX_FONT_SIZE,
    MAX_PEN_WIDTH,
    MIN_FONT_SIZE,
    MIN_PEN_WIDTH,
    OCR_LANGUAGES,
    PIXELATE_BLOCK_SIZE,
    PIXELATE_MAX_BLOCK,
    PIXELATE_MIN_BLOCK,
    TOOLS,
    TRANSLATION_LANGUAGES,
)


class EditorToolbar(QWidget):
    """Bottom toolbar of the editor."""

    tool_changed = pyqtSignal(str)
    color_changed = pyqtSignal(str)
    pen_width_changed = pyqtSignal(int)
    undo_requested = pyqtSignal()
    redo_requested = pyqtSignal()
    save_requested = pyqtSignal()
    copy_requested = pyqtSignal()
    close_requested = pyqtSignal()

    font_changed = pyqtSignal(str)
    font_size_changed = pyqtSignal(int)
    font_style_changed = pyqtSignal(dict)

    eraser_size_changed = pyqtSignal(int)
    remove_bg_requested = pyqtSignal()

    ocr_requested = pyqtSignal()
    ocr_region_requested = pyqtSignal()
    ocr_lang_changed = pyqtSignal(str)

    translate_requested = pyqtSignal(str, str)
    translation_target_changed = pyqtSignal(str)

    lens_analyze_requested = pyqtSignal()
    lens_region_requested = pyqtSignal()

    # Crop / zoom
    crop_applied = pyqtSignal(tuple)
    zoom_in_requested = pyqtSignal()
    zoom_out_requested = pyqtSignal()
    zoom_reset_requested = pyqtSignal()
    zoom_fit_requested = pyqtSignal()

    # Pixelate / numbering / eyedropper
    pixelate_size_changed = pyqtSignal(int)
    numbering_reset_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.current_tool = "arrow"
        self.current_color = DEFAULT_COLOR
        self.current_font = DEFAULT_FONT
        self.current_font_size = DEFAULT_FONT_SIZE
        self.font_bold = False
        self.font_italic = False
        self.font_underline = False
        self.eraser_brush_size = ERASER_BRUSH_SIZE
        self.current_ocr_lang = DEFAULT_OCR_LANG
        self.pixelate_block_size = PIXELATE_BLOCK_SIZE
        self.numbering_counter = 1
        self._init_ui()

    # ------------------------------------------------------------------
    def _init_ui(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(4)

        top_row = QWidget()
        layout = QHBoxLayout(top_row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        outer.addWidget(top_row)

        self.controls_row = QWidget()
        self.controls_layout = QHBoxLayout(self.controls_row)
        self.controls_layout.setContentsMargins(0, 2, 0, 0)
        self.controls_layout.setSpacing(5)
        self.controls_row.hide()
        outer.addWidget(self.controls_row)

        self.tool_buttons = {}
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)

        for tool_name, icon in TOOLS.items():
            btn = QPushButton(icon)
            btn.setFixedSize(34, 34)
            btn.setCheckable(True)
            btn.setToolTip(self._tool_tooltip(tool_name))
            btn.setStyleSheet(self._tool_style())
            btn.clicked.connect(lambda _checked, t=tool_name: self.select_tool(t))
            self.tool_group.addButton(btn)
            self.tool_buttons[tool_name] = btn
            layout.addWidget(btn)

        self.tool_buttons[self.current_tool].setChecked(True)
        layout.addWidget(self._separator())

        # Zoom controls
        zoom_widget = QWidget()
        zoom_layout = QHBoxLayout(zoom_widget)
        zoom_layout.setContentsMargins(0, 0, 0, 0)
        zoom_layout.setSpacing(2)

        zoom_out_btn = self._zoom_button("−", "Alejar (Ctrl+-)")
        zoom_out_btn.clicked.connect(self.zoom_out_requested.emit)
        zoom_layout.addWidget(zoom_out_btn)

        self.zoom_label = QLabel("100%")
        self.zoom_label.setFixedWidth(46)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setStyleSheet("font-size: 11px; color: #7f8c8d;")
        zoom_layout.addWidget(self.zoom_label)

        zoom_in_btn = self._zoom_button("+", "Acercar (Ctrl++)")
        zoom_in_btn.clicked.connect(self.zoom_in_requested.emit)
        zoom_layout.addWidget(zoom_in_btn)

        zoom_fit_btn = self._zoom_button("⊡", "Ajustar a ventana (Ctrl+F)")
        zoom_fit_btn.clicked.connect(self.zoom_fit_requested.emit)
        zoom_layout.addWidget(zoom_fit_btn)

        zoom_reset_btn = self._zoom_button(
            "1:1", "Zoom 100% (Ctrl+0)", width=34)
        zoom_reset_btn.clicked.connect(self.zoom_reset_requested.emit)
        zoom_layout.addWidget(zoom_reset_btn)

        layout.addWidget(zoom_widget)
        layout.addWidget(self._separator())

        # Text controls
        self.text_controls = QWidget()
        text_layout = QHBoxLayout(self.text_controls)
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(5)

        self.font_combo = QComboBox()
        self.font_combo.setFixedWidth(140)
        self.font_combo.addItems(AVAILABLE_FONTS)
        self.font_combo.setCurrentText(self.current_font)
        self.font_combo.currentTextChanged.connect(self._on_font_changed)
        text_layout.addWidget(self.font_combo)

        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(MIN_FONT_SIZE, MAX_FONT_SIZE)
        self.font_size_spin.setValue(self.current_font_size)
        self.font_size_spin.setFixedWidth(58)
        self.font_size_spin.valueChanged.connect(self._on_font_size_changed)
        text_layout.addWidget(self.font_size_spin)

        self.bold_btn = self._style_button("B", "Negrita", bold=True)
        self.italic_btn = self._style_button("I", "Cursiva", italic=True)
        self.underline_btn = self._style_button("U", "Subrayado", underline=True)
        for btn in (self.bold_btn, self.italic_btn, self.underline_btn):
            btn.clicked.connect(self._on_style_changed)
            text_layout.addWidget(btn)

        text_layout.addStretch()
        self.text_controls.hide()
        self.controls_layout.addWidget(self.text_controls)

        # Eraser / remove background controls
        self.eraser_controls = QWidget()
        eraser_layout = QHBoxLayout(self.eraser_controls)
        eraser_layout.setContentsMargins(0, 0, 0, 0)
        eraser_layout.setSpacing(5)

        eraser_label = QLabel("Pincel:")
        eraser_layout.addWidget(eraser_label)
        self.eraser_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.eraser_size_slider.setRange(5, 100)
        self.eraser_size_slider.setValue(self.eraser_brush_size)
        self.eraser_size_slider.setFixedWidth(130)
        self.eraser_size_slider.valueChanged.connect(self._on_eraser_size_changed)
        eraser_layout.addWidget(self.eraser_size_slider)

        self.eraser_size_label = QLabel(f"{self.eraser_brush_size}px")
        self.eraser_size_label.setFixedWidth(38)
        eraser_layout.addWidget(self.eraser_size_label)

        remove_bg_btn = QPushButton("🎭 Eliminar fondo")
        remove_bg_btn.setFixedHeight(32)
        remove_bg_btn.setStyleSheet(self._action_style("#9b59b6", "#8e44ad"))
        remove_bg_btn.clicked.connect(self.remove_bg_requested.emit)
        eraser_layout.addWidget(remove_bg_btn)

        eraser_layout.addStretch()
        self.eraser_controls.hide()
        self.controls_layout.addWidget(self.eraser_controls)

        # OCR controls
        self.ocr_controls = QWidget()
        ocr_layout = QHBoxLayout(self.ocr_controls)
        ocr_layout.setContentsMargins(0, 0, 0, 0)
        ocr_layout.setSpacing(5)

        self.ocr_lang_combo = QComboBox()
        self.ocr_lang_combo.setFixedWidth(130)
        for code, name in OCR_LANGUAGES.items():
            self.ocr_lang_combo.addItem(name, code)
        self.ocr_lang_combo.setCurrentIndex(
            max(0, list(OCR_LANGUAGES).index(DEFAULT_OCR_LANG)))
        self.ocr_lang_combo.currentIndexChanged.connect(self._on_ocr_lang_changed)
        ocr_layout.addWidget(self.ocr_lang_combo)

        self.trans_lang_combo = QComboBox()
        self.trans_lang_combo.setFixedWidth(155)
        for code, name in TRANSLATION_LANGUAGES.items():
            self.trans_lang_combo.addItem(name, code)
        self.trans_lang_combo.setCurrentIndex(
            max(0, list(TRANSLATION_LANGUAGES).index(DEFAULT_TRANSLATION_TARGET)))
        self.trans_lang_combo.currentIndexChanged.connect(
            self._on_trans_lang_changed)
        ocr_layout.addWidget(self.trans_lang_combo)

        ocr_full_btn = QPushButton("🔍 OCR")
        ocr_full_btn.setFixedSize(82, 32)
        ocr_full_btn.setStyleSheet(self._action_style("#e67e22", "#d35400"))
        ocr_full_btn.setToolTip("Reconocer todo el texto de la imagen")
        ocr_full_btn.clicked.connect(self.ocr_requested.emit)
        ocr_layout.addWidget(ocr_full_btn)

        ocr_region_btn = QPushButton("✂ Región")
        ocr_region_btn.setFixedSize(92, 32)
        ocr_region_btn.setStyleSheet(self._action_style("#e67e22", "#d35400"))
        ocr_region_btn.setToolTip("Arrastra sobre la imagen para elegir la región")
        ocr_region_btn.clicked.connect(self._on_ocr_region_clicked)
        ocr_layout.addWidget(ocr_region_btn)

        self.translate_btn = QPushButton("🌐 Traducir")
        self.translate_btn.setFixedSize(100, 32)
        self.translate_btn.setStyleSheet(self._action_style("#16a085", "#138d75"))
        self.translate_btn.clicked.connect(self._on_translate_clicked)
        self.translate_btn.setEnabled(False)
        ocr_layout.addWidget(self.translate_btn)

        ocr_layout.addStretch()
        self.ocr_controls.hide()
        self.controls_layout.addWidget(self.ocr_controls)

        # Lens controls
        self.lens_controls = QWidget()
        lens_layout = QHBoxLayout(self.lens_controls)
        lens_layout.setContentsMargins(0, 0, 0, 0)
        lens_layout.setSpacing(5)

        lens_full_btn = QPushButton("🔎 Analizar imagen")
        lens_full_btn.setFixedHeight(32)
        lens_full_btn.setStyleSheet(self._action_style("#8e44ad", "#7d3c98"))
        lens_full_btn.clicked.connect(self.lens_analyze_requested.emit)
        lens_layout.addWidget(lens_full_btn)

        lens_region_btn = QPushButton("✂ Analizar región")
        lens_region_btn.setFixedHeight(32)
        lens_region_btn.setStyleSheet(self._action_style("#9b59b6", "#8e44ad"))
        lens_region_btn.clicked.connect(self.lens_region_requested.emit)
        lens_layout.addWidget(lens_region_btn)

        lens_layout.addStretch()
        self.lens_controls.hide()
        self.controls_layout.addWidget(self.lens_controls)

        # Pixelate controls
        self.pixelate_controls = QWidget()
        pixelate_layout = QHBoxLayout(self.pixelate_controls)
        pixelate_layout.setContentsMargins(0, 0, 0, 0)
        pixelate_layout.setSpacing(5)

        pixelate_label = QLabel("Tamaño de bloque:")
        pixelate_label.setStyleSheet("font-size: 11px;")
        pixelate_layout.addWidget(pixelate_label)

        self.pixelate_size_slider = QSlider(Qt.Orientation.Horizontal)
        self.pixelate_size_slider.setRange(
            PIXELATE_MIN_BLOCK, PIXELATE_MAX_BLOCK)
        self.pixelate_size_slider.setValue(self.pixelate_block_size)
        self.pixelate_size_slider.setFixedWidth(150)
        self.pixelate_size_slider.valueChanged.connect(
            self._on_pixelate_size_changed)
        pixelate_layout.addWidget(self.pixelate_size_slider)

        self.pixelate_size_label = QLabel(f"{self.pixelate_block_size}px")
        self.pixelate_size_label.setFixedWidth(40)
        self.pixelate_size_label.setStyleSheet("font-size: 11px;")
        pixelate_layout.addWidget(self.pixelate_size_label)

        pixelate_hint = QLabel("Arrastra sobre la zona a censurar")
        pixelate_hint.setStyleSheet("font-size: 10px; color: #7f8c8d;")
        pixelate_layout.addWidget(pixelate_hint)
        pixelate_layout.addStretch()
        self.pixelate_controls.hide()
        self.controls_layout.addWidget(self.pixelate_controls)

        # Numbering controls
        self.numbering_controls = QWidget()
        numbering_layout = QHBoxLayout(self.numbering_controls)
        numbering_layout.setContentsMargins(0, 0, 0, 0)
        numbering_layout.setSpacing(5)

        numbering_info = QLabel("Próximo número:")
        numbering_info.setStyleSheet("font-size: 11px;")
        numbering_layout.addWidget(numbering_info)

        self.numbering_label = QLabel("1")
        self.numbering_label.setFixedWidth(35)
        self.numbering_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.numbering_label.setStyleSheet("""
            font-size: 14px;
            font-weight: bold;
            color: #e74c3c;
            background-color: #ffeaa7;
            border-radius: 10px;
            padding: 2px 8px;
        """)
        numbering_layout.addWidget(self.numbering_label)

        reset_btn = QPushButton("🔄 Reiniciar")
        reset_btn.setFixedHeight(30)
        reset_btn.setStyleSheet(self._action_style("#e67e22", "#d35400"))
        reset_btn.setToolTip("Reiniciar contador de numeración a 1")
        reset_btn.clicked.connect(self.numbering_reset_requested.emit)
        numbering_layout.addWidget(reset_btn)

        numbering_hint = QLabel(
            "Haz clic en la imagen para agregar números")
        numbering_hint.setStyleSheet(
            "font-size: 10px; color: #7f8c8d; padding: 0 10px;")
        numbering_layout.addWidget(numbering_hint)
        numbering_layout.addStretch()
        self.numbering_controls.hide()
        self.controls_layout.addWidget(self.numbering_controls)

        # Eyedropper controls
        self.eyedropper_controls = QWidget()
        eyedropper_layout = QHBoxLayout(self.eyedropper_controls)
        eyedropper_layout.setContentsMargins(0, 0, 0, 0)
        eyedropper_layout.setSpacing(5)

        eyedropper_info = QLabel(
            "💉 Haz clic en la imagen para seleccionar un color")
        eyedropper_info.setStyleSheet("font-size: 11px; color: #7f8c8d;")
        eyedropper_layout.addWidget(eyedropper_info)

        self.eyedropper_preview = QLabel()
        self.eyedropper_preview.setFixedSize(28, 28)
        self.eyedropper_preview.setStyleSheet(
            "background-color: #ffffff; border: 2px solid #bdc3c7;"
            " border-radius: 5px;")
        eyedropper_layout.addWidget(self.eyedropper_preview)

        self.eyedropper_color_label = QLabel("Ninguno")
        self.eyedropper_color_label.setStyleSheet(
            "font-size: 11px; color: #7f8c8d;")
        eyedropper_layout.addWidget(self.eyedropper_color_label)

        eyedropper_layout.addStretch()
        self.eyedropper_controls.hide()
        self.controls_layout.addWidget(self.eyedropper_controls)

        layout.addStretch()

        # General controls row (always visible, keeps the tool row compact)
        self.general_row = QWidget()
        general_row_layout = QHBoxLayout(self.general_row)
        general_row_layout.setContentsMargins(0, 2, 0, 0)
        general_row_layout.setSpacing(5)

        self.general_controls = QWidget()
        general_layout = QHBoxLayout(self.general_controls)
        general_layout.setContentsMargins(0, 0, 0, 0)
        general_layout.setSpacing(4)

        self.color_btn = QPushButton("🎨")
        self.color_btn.setFixedSize(38, 38)
        self.color_btn.setToolTip("Color del trazo / texto")
        self.color_btn.clicked.connect(self.pick_color)
        general_layout.addWidget(self.color_btn)
        self._refresh_color_button()

        width_label = QLabel("Grosor:")
        general_layout.addWidget(width_label)
        self.width_spin = QSpinBox()
        self.width_spin.setRange(MIN_PEN_WIDTH, MAX_PEN_WIDTH)
        self.width_spin.setValue(DEFAULT_PEN_WIDTH)
        self.width_spin.setFixedWidth(52)
        self.width_spin.valueChanged.connect(self.pen_width_changed.emit)
        general_layout.addWidget(self.width_spin)

        undo_btn = self._icon_button("↩", "Deshacer (Ctrl+Z)")
        undo_btn.clicked.connect(self.undo_requested.emit)
        general_layout.addWidget(undo_btn)

        redo_btn = self._icon_button("↪", "Rehacer (Ctrl+Y)")
        redo_btn.clicked.connect(self.redo_requested.emit)
        general_layout.addWidget(redo_btn)

        general_row_layout.addWidget(self.general_controls)
        general_row_layout.addStretch()

        copy_btn = self._icon_button("📋", "Copiar al portapapeles (Ctrl+C)")
        copy_btn.clicked.connect(self.copy_requested.emit)
        general_row_layout.addWidget(copy_btn)

        save_btn = self._icon_button("💾", "Guardar (Ctrl+S)")
        save_btn.clicked.connect(self.save_requested.emit)
        general_row_layout.addWidget(save_btn)

        close_btn = self._icon_button("✖", "Cerrar (Esc)")
        close_btn.setStyleSheet(
            self._action_style("#e74c3c", "#c0392b", radius=6))
        close_btn.clicked.connect(self.close_requested.emit)
        general_row_layout.addWidget(close_btn)

        outer.insertWidget(1, self.general_row)

    # ------------------------------------------------------------------
    # Styling helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _tool_style():
        return """
            QPushButton { border: 1px solid #bdc3c7; border-radius: 6px;
                          background-color: #f8f9fa; font-size: 17px; }
            QPushButton:hover { background-color: #e9ecef; }
            QPushButton:checked { background-color: #3498db; color: white;
                                  border-color: #2980b9; }
        """

    @staticmethod
    def _action_style(color, hover, radius=5):
        return f"""
            QPushButton {{ background-color: {color}; color: white;
                          font-size: 12px; font-weight: bold;
                          border-radius: {radius}px; padding: 0 10px; }}
            QPushButton:hover {{ background-color: {hover}; }}
            QPushButton:disabled {{ background-color: #95a5a6; }}
        """

    def _icon_button(self, icon, tooltip):
        btn = QPushButton(icon)
        btn.setFixedSize(38, 38)
        btn.setToolTip(tooltip)
        btn.setStyleSheet("""
            QPushButton { border: 1px solid #bdc3c7; border-radius: 6px;
                          background-color: #f8f9fa; font-size: 15px; }
            QPushButton:hover { background-color: #e9ecef; }
        """)
        return btn

    @staticmethod
    def _zoom_button(text, tooltip, width=28):
        btn = QPushButton(text)
        btn.setFixedSize(width, 28)
        btn.setToolTip(tooltip)
        btn.setStyleSheet(
            "QPushButton { border: 1px solid #bdc3c7; border-radius: 5px;"
            " background-color: #f8f9fa; font-size: 13px; font-weight: bold; }"
            "QPushButton:hover { background-color: #e9ecef; }")
        return btn

    def _style_button(self, text, tooltip, bold=False, italic=False,
                      underline=False):
        btn = QPushButton(text)
        btn.setFixedSize(32, 32)
        btn.setCheckable(True)
        btn.setToolTip(tooltip)
        css = "QPushButton { border: 1px solid #bdc3c7; border-radius: 5px; }"
        if bold:
            css += "QPushButton { font-weight: bold; }"
        if italic:
            css += "QPushButton { font-style: italic; }"
        if underline:
            css += "QPushButton { text-decoration: underline; }"
        css += "QPushButton:checked { background-color: #3498db; color: white; }"
        btn.setStyleSheet(css)
        return btn

    @staticmethod
    def _separator():
        line = QFrame()
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFrameShadow(QFrame.Shadow.Sunken)
        return line

    @staticmethod
    def _tool_tooltip(tool_name):
        tooltips = {
            "arrow": "Flecha (arrastra) [A]",
            "rectangle": "Rectángulo (arrastra) [R]",
            "blur": "Desenfocar zona (arrastra) [B]",
            "highlighter": "Marcador resaltador (arrastra) [H]",
            "text": "Texto (clic en la imagen) [T]",
            "eraser_brush": "Borrador pincel (pinta sobre la zona)",
            "eraser_lasso": "Borrador lazo (rodea la zona)",
            "remove_bg": "Eliminar fondo con IA",
            "ocr": "OCR: reconocer texto [O]",
            "lens": "Lens: analizar imagen con IA [L]",
            "crop": "Recortar (arrastra sobre el área) [C]",
            "pixelate": "Pixelar / censurar zona (arrastra) [P]",
            "numbering": "Numeración de pasos (clic) [N]",
            "eyedropper": "Selector de color (clic) [I]",
        }
        return tooltips.get(tool_name, tool_name)

    # ------------------------------------------------------------------
    # Tool selection
    # ------------------------------------------------------------------
    def select_tool(self, tool_name):
        self.current_tool = tool_name
        for name, btn in self.tool_buttons.items():
            btn.setChecked(name == tool_name)

        self.text_controls.setVisible(tool_name == "text")
        self.eraser_controls.setVisible(
            tool_name in ("eraser_brush", "eraser_lasso", "remove_bg"))
        self.ocr_controls.setVisible(tool_name == "ocr")
        self.lens_controls.setVisible(tool_name == "lens")
        self.pixelate_controls.setVisible(tool_name == "pixelate")
        self.numbering_controls.setVisible(tool_name == "numbering")
        self.eyedropper_controls.setVisible(tool_name == "eyedropper")
        self.controls_row.setVisible(
            tool_name in ("text", "eraser_brush", "eraser_lasso",
                          "remove_bg", "ocr", "lens", "pixelate",
                          "numbering", "eyedropper"))

        self.tool_changed.emit(tool_name)

    # ------------------------------------------------------------------
    # New tool handlers
    # ------------------------------------------------------------------
    def _on_pixelate_size_changed(self, value):
        self.pixelate_block_size = int(value)
        self.pixelate_size_label.setText(f"{value}px")
        self.pixelate_size_changed.emit(int(value))

    def update_numbering_label(self, number):
        self.numbering_counter = int(number)
        self.numbering_label.setText(str(number))

    def reset_numbering(self):
        self.numbering_counter = 1
        self.numbering_label.setText("1")

    def update_eyedropper_preview(self, color_hex):
        self.eyedropper_preview.setStyleSheet(
            f"background-color: {color_hex}; border: 2px solid #bdc3c7;"
            " border-radius: 5px;")
        self.eyedropper_color_label.setText(color_hex)

    def set_color(self, color_hex, emit=True):
        self.current_color = color_hex
        self._refresh_color_button()
        if emit:
            self.color_changed.emit(color_hex)

    def update_zoom_label(self, zoom_level):
        self.zoom_label.setText(f"{zoom_level * 100:.0f}%")

    # ------------------------------------------------------------------
    # Handlers
    # ------------------------------------------------------------------
    def pick_color(self):
        color = QColorDialog.getColor(QColor(self.current_color), self,
                                      "Elegir color")
        if color.isValid():
            self.current_color = color.name()
            self._refresh_color_button()
            self.color_changed.emit(self.current_color)

    def _refresh_color_button(self):
        self.color_btn.setStyleSheet(
            f"QPushButton {{ background-color: {self.current_color};"
            " border: 2px solid #2c3e50; border-radius: 6px; }"
        )

    def _on_font_changed(self, font_name):
        self.current_font = font_name
        self.font_changed.emit(font_name)

    def _on_font_size_changed(self, size):
        self.current_font_size = size
        self.font_size_changed.emit(size)

    def _on_style_changed(self):
        self.font_bold = self.bold_btn.isChecked()
        self.font_italic = self.italic_btn.isChecked()
        self.font_underline = self.underline_btn.isChecked()
        self.font_style_changed.emit({
            "bold": self.font_bold,
            "italic": self.font_italic,
            "underline": self.font_underline,
        })

    def _on_eraser_size_changed(self, value):
        self.eraser_brush_size = value
        self.eraser_size_label.setText(f"{value}px")
        self.eraser_size_changed.emit(value)

    def _on_ocr_lang_changed(self, index):
        lang_code = self.ocr_lang_combo.itemData(index)
        self.current_ocr_lang = lang_code
        self.ocr_lang_changed.emit(lang_code)

    def _on_trans_lang_changed(self, index):
        self.translation_target_changed.emit(self.trans_lang_combo.itemData(index))

    def _on_ocr_region_clicked(self):
        self.ocr_region_requested.emit()

    def _on_translate_clicked(self):
        target = self.trans_lang_combo.currentData()
        self.translate_requested.emit(self.current_ocr_lang, target)

    def enable_translate_button(self, enabled=True):
        self.translate_btn.setEnabled(enabled)

    def current_translation_target(self):
        return self.trans_lang_combo.currentData()
