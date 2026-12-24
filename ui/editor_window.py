"""
Editor Window
=============
Main editing window: zoom/pan canvas, drawing tools, crop, pixelate,
numbering, eyedropper, OCR, translation, vision and background removal.
"""

import os
from datetime import datetime

import cv2
import numpy as np
from PyQt6.QtCore import QEvent, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QInputDialog, QLabel,
    QMainWindow, QVBoxLayout, QWidget,
)

from config import (
    CROP_MIN_SIZE,
    DEFAULT_COLOR,
    DEFAULT_PEN_WIDTH,
    OCR_TO_TRANSLATE_CODE,
    SCREENSHOTS_DIR,
    TOOL_SHORTCUTS,
    TRANSLATION_LANGUAGES,
)
from core.capture import capture
from core.commands import (
    CropCommand, DrawCommand, OCRDrawCommand, PixelateCommand,
    RegionEditCommand, ReplaceImageCommand, NumberMarkerCommand,
    VisionDrawCommand,
)
from core.editor import ImageEditor
from core.history import HistoryManager
from core.ocr_engine import OCREngine
from core.translator import Translator
from core.vision_engine import VisionEngine
from ui.canvas import ImageCanvas
from ui.loading_overlay import LoadingOverlay
from ui.ocr_panel import OCRPanel
from ui.qt_utils import numpy_to_qimage
from ui.toast import ToastNotification
from ui.toolbar import EditorToolbar
from ui.vision_panel import VisionPanel

# Keep running workers alive even if their window is closed while they work.
_ACTIVE_WORKERS = set()


class OCRWorker(QThread):
    result_ready = pyqtSignal(dict)

    def __init__(self, ocr_engine, image, region=None):
        super().__init__()
        self.ocr_engine = ocr_engine
        self.image = np.array(image, copy=True)
        self.region = region

    def run(self):
        try:
            result = self.ocr_engine.recognize_text(self.image, self.region)
        except Exception as exc:  # noqa: BLE001
            result = {"success": False, "texts": [], "full_text": "",
                      "error": str(exc)}
        self.result_ready.emit(result)


class TranslationWorker(QThread):
    result_ready = pyqtSignal(dict)

    def __init__(self, translator, texts, source, target):
        super().__init__()
        self.translator = translator
        self.texts = list(texts)
        self.source = source
        self.target = target

    def run(self):
        try:
            result = self.translator.translate_list(
                self.texts, self.source, self.target)
        except Exception as exc:  # noqa: BLE001
            result = {"success": False, "translations": [],
                      "detected_lang": None, "error": str(exc)}
        self.result_ready.emit(result)


class VisionWorker(QThread):
    result_ready = pyqtSignal(dict)

    def __init__(self, vision_engine, image):
        super().__init__()
        self.vision_engine = vision_engine
        self.image = np.array(image, copy=True)

    def run(self):
        try:
            result = self.vision_engine.analyze_image(self.image)
        except Exception as exc:  # noqa: BLE001
            result = {
                "classification": {"success": False, "labels": [],
                                   "error": str(exc)},
                "detection": {"success": False, "objects": [],
                              "error": str(exc)},
                "success": False,
            }
        self.result_ready.emit(result)


class RemoveBackgroundWorker(QThread):
    result_ready = pyqtSignal(dict)

    def __init__(self, editor, image):
        super().__init__()
        self.editor = editor
        self.image = np.array(image, copy=True)

    def run(self):
        try:
            rgba = self.editor.remove_background(self.image)
            final = self.editor.composite_on_background(
                rgba, (255, 255, 255))
            self.result_ready.emit(
                {"success": True, "image": final, "error": None})
        except Exception as exc:  # noqa: BLE001
            self.result_ready.emit(
                {"success": False, "image": None, "error": str(exc)})


class EditorWindow(QMainWindow):
    def __init__(self, image, saved_path=None):
        super().__init__()
        self.setWindowTitle("QuickSnap - Editor")
        self.resize(1250, 760)
        self.setMinimumSize(1050, 620)
        self.setAcceptDrops(True)

        self.editor = ImageEditor(image)
        self.history = HistoryManager()
        self.history.reset(self.editor.current_image)

        self.saved_path = saved_path
        self.ocr_engine = OCREngine()
        self.translator = Translator()
        self.vision_engine = VisionEngine()

        self.current_tool = "arrow"
        self.current_color = DEFAULT_COLOR
        self.pen_width = DEFAULT_PEN_WIDTH
        self.pending_text_position = None

        self._drawing = False
        self._drag_start = None
        self._drag_end = None
        self._brush_points = []
        self._lasso_points = []

        self._selection_kind = None
        self._selection_start = None
        self._selection_end = None

        self._crop_active = False
        self._crop_start = None
        self._crop_end = None

        self.ocr_result = None
        self.ocr_worker = None
        self.translation_worker = None
        self.vision_worker = None
        self.remove_bg_worker = None

        self._init_ui()
        self._connect_shortcuts()
        self._refresh_canvas()
        self._set_status(
            "Listo. Arrastra sobre la imagen para usar la herramienta activa.")

    # ------------------------------------------------------------------
    # UI
    # ------------------------------------------------------------------
    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QHBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        self.canvas = ImageCanvas()
        self.canvas.mouse_pressed.connect(self._on_press)
        self.canvas.mouse_moved.connect(self._on_move)
        self.canvas.mouse_released.connect(self._on_release)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.installEventFilter(self)
        left_layout.addWidget(self.canvas, stretch=1)

        self.toolbar = EditorToolbar()
        self._connect_toolbar()
        left_layout.addWidget(self.toolbar)
        main_layout.addWidget(left, stretch=1)

        self.right_widget = QWidget()
        right_layout = QVBoxLayout(self.right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        self.ocr_panel = OCRPanel()
        self.ocr_panel.copy_original_requested.connect(self._copy_ocr_original)
        self.ocr_panel.copy_translation_requested.connect(
            self._copy_ocr_translation)
        self.ocr_panel.close_requested.connect(self._close_ocr_panel)
        self.ocr_panel.clear_requested.connect(self._on_ocr_clear)
        self.ocr_panel.hide()
        right_layout.addWidget(self.ocr_panel)

        self.vision_panel = VisionPanel()
        self.vision_panel.close_requested.connect(self._close_vision_panel)
        self.vision_panel.clear_requested.connect(self._on_vision_clear)
        self.vision_panel.hide()
        right_layout.addWidget(self.vision_panel)

        self.right_widget.hide()
        main_layout.addWidget(self.right_widget)

        self.statusBar().showMessage("Listo")
        self._zoom_status = QLabel("Zoom: 100%")
        self._mem_status = QLabel("Historial: 0.0 MB")
        self.statusBar().addPermanentWidget(self._mem_status)
        self.statusBar().addPermanentWidget(self._zoom_status)

        # Overlay covers the whole window while long operations run.
        self.loading_overlay = LoadingOverlay(self)
        self.loading_overlay.hide()

    def _connect_toolbar(self):
        tb = self.toolbar
        tb.tool_changed.connect(self._on_tool_changed)
        tb.color_changed.connect(self._on_color_changed)
        tb.pen_width_changed.connect(self._on_pen_width_changed)
        tb.undo_requested.connect(self._undo)
        tb.redo_requested.connect(self._redo)
        tb.save_requested.connect(self._save)
        tb.copy_requested.connect(self._copy_to_clipboard)
        tb.close_requested.connect(self.close)
        tb.font_changed.connect(self._on_font_changed)
        tb.font_size_changed.connect(self._on_font_size_changed)
        tb.font_style_changed.connect(self._on_font_style_changed)
        tb.eraser_size_changed.connect(self._on_eraser_size_changed)
        tb.remove_bg_requested.connect(self._remove_background)
        tb.ocr_requested.connect(lambda: self._run_ocr(None))
        tb.ocr_region_requested.connect(self._hint_ocr_region)
        tb.ocr_lang_changed.connect(self._on_ocr_lang_changed)
        tb.translate_requested.connect(self._translate)
        tb.lens_analyze_requested.connect(lambda: self._run_lens(None))
        tb.lens_region_requested.connect(self._hint_lens_region)

        tb.zoom_in_requested.connect(self.canvas.zoom_in)
        tb.zoom_out_requested.connect(self.canvas.zoom_out)
        tb.zoom_reset_requested.connect(self.canvas.reset_zoom)
        tb.zoom_fit_requested.connect(self.canvas.fit_to_window)

        tb.pixelate_size_changed.connect(self._on_pixelate_size_changed)
        tb.numbering_reset_requested.connect(self._on_numbering_reset)

    def _connect_shortcuts(self):
        self._shortcuts = []
        for sequence, slot in (
            (QKeySequence.StandardKey.Undo, self._undo),
            (QKeySequence("Ctrl+Y"), self._redo),
            (QKeySequence.StandardKey.Save, self._save),
            (QKeySequence.StandardKey.Copy, self._copy_to_clipboard),
            (QKeySequence(Qt.Key.Key_Escape), self._handle_escape),
        ):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(slot)
            self._shortcuts.append(shortcut)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "loading_overlay"):
            self.loading_overlay.setGeometry(self.rect())

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    def _refresh_canvas(self):
        self.canvas.set_image(self.editor.current_image)
        self._update_memory_status()

    def _set_status(self, text):
        self.statusBar().showMessage(text, 8000)

    def _update_memory_status(self):
        if hasattr(self, "_mem_status"):
            mem = self.history.get_memory_usage_mb()
            self._mem_status.setText(f"Historial: {mem['total_mb']:.1f} MB")

    def _execute(self, command):
        """Execute a command, update the canvas and memory indicator."""
        self.editor.current_image = self.history.execute_command(
            command, self.editor.current_image)
        self._refresh_canvas()
        return self.editor.current_image

    @staticmethod
    def _pt(point):
        return (int(point.x()), int(point.y()))

    @staticmethod
    def _track_worker(worker):
        _ACTIVE_WORKERS.add(worker)
        worker.result_ready.connect(lambda: _ACTIVE_WORKERS.discard(worker))
        worker.result_ready.connect(worker.deleteLater)

    def _cancel_interaction(self):
        self._drawing = False
        self._drag_start = None
        self._drag_end = None
        self._brush_points = []
        self._lasso_points = []
        self._selection_kind = None
        self._selection_start = None
        self._selection_end = None
        self._crop_active = False
        self._crop_start = None
        self._crop_end = None
        self._refresh_canvas()

    def _on_zoom_changed(self, level):
        self.toolbar.update_zoom_label(level)
        self._zoom_status.setText(f"Zoom: {level * 100:.0f}%")

    # ------------------------------------------------------------------
    # Toolbar handlers
    # ------------------------------------------------------------------
    def _on_tool_changed(self, tool_name):
        self._cancel_interaction()
        self.current_tool = tool_name
        if tool_name == "text":
            self.canvas.set_tool_cursor(Qt.CursorShape.IBeamCursor)
            self._set_status("Texto: haz clic en la imagen para escribir.")
            return

        self.canvas.set_tool_cursor(Qt.CursorShape.CrossCursor)
        hints = {
            "arrow": "Flecha: arrastra para dibujar. Rueda+Ctrl para zoom.",
            "rectangle": "Rectángulo: arrastra para dibujar.",
            "blur": "Desenfoque: arrastra sobre la zona a ocultar.",
            "highlighter": "Marcador: arrastra para resaltar.",
            "eraser_brush": "Borrador pincel: pinta sobre la zona a borrar.",
            "eraser_lasso": "Borrador lazo: rodea la zona a borrar.",
            "remove_bg": "Pulsa «Eliminar fondo» para procesar la imagen.",
            "ocr": "OCR: arrastra para seleccionar la región de texto.",
            "lens": "Lens: arrastra para analizar una región.",
            "crop": "Recortar: arrastra para elegir el área a conservar.",
            "pixelate": "Pixelar: arrastra para censurar una zona.",
            "numbering": "Numeración: haz clic para agregar el siguiente número.",
            "eyedropper": "Cuentagotas: haz clic para tomar un color.",
        }
        self._set_status(hints.get(tool_name, tool_name))

    def _on_color_changed(self, color):
        self.current_color = color
        self.editor.color = color

    def _on_pen_width_changed(self, width):
        self.pen_width = width
        self.editor.pen_width = width

    def _on_font_changed(self, font_name):
        self.editor.font_family = font_name

    def _on_font_size_changed(self, size):
        self.editor.font_size = size

    def _on_font_style_changed(self, styles):
        self.editor.font_bold = styles["bold"]
        self.editor.font_italic = styles["italic"]
        self.editor.font_underline = styles["underline"]

    def _on_eraser_size_changed(self, size):
        self.editor.eraser_brush_size = size

    def _on_ocr_lang_changed(self, lang):
        self.ocr_engine.change_language(lang)

    def _on_pixelate_size_changed(self, size):
        self.editor.pixelate_block_size = int(size)

    # ------------------------------------------------------------------
    # Mouse interaction
    # ------------------------------------------------------------------
    def _on_press(self, point):
        pos = self._pt(point)

        if self.current_tool == "text":
            self._ask_text(pos)
            return

        if self.current_tool in ("ocr", "lens"):
            self._selection_kind = self.current_tool
            self._selection_start = pos
            self._selection_end = pos
            return

        if self.current_tool == "crop":
            self._crop_active = True
            self._crop_start = pos
            self._crop_end = pos
            return

        if self.current_tool == "eraser_brush":
            self._drawing = True
            self._brush_points = [pos]
            return

        if self.current_tool == "eraser_lasso":
            self._drawing = True
            self._lasso_points = [pos]
            return

        if self.current_tool == "numbering":
            self._add_number_at(pos)
            return

        if self.current_tool == "eyedropper":
            self._pick_color_at(pos)
            return

        if self.current_tool in (
                "arrow", "rectangle", "blur", "highlighter", "pixelate"):
            self._drawing = True
            self._drag_start = pos
            self._drag_end = pos

    def _on_move(self, point):
        pos = self._pt(point)

        if self._selection_kind and self._selection_start:
            self._selection_end = pos
            self._preview_selection()
            return

        if self._crop_active and self._crop_start:
            self._crop_end = pos
            self._preview_crop()
            return

        if not self._drawing:
            return

        if self.current_tool == "eraser_brush":
            if not self._brush_points or pos != self._brush_points[-1]:
                self._brush_points.append(pos)
            self._preview_brush()
        elif self.current_tool == "eraser_lasso":
            if not self._lasso_points or pos != self._lasso_points[-1]:
                self._lasso_points.append(pos)
            self._preview_lasso()
        elif self._drag_start:
            self._drag_end = pos
            self._preview_shape()

    def _on_release(self, point):
        pos = self._pt(point)

        if self._crop_active:
            self._crop_end = pos
            self._apply_crop()
            return

        if self._selection_kind:
            kind = self._selection_kind
            self._selection_end = pos
            region = self._selection_region()
            self._selection_kind = None
            self._refresh_canvas()
            if region is None:
                self._set_status("Región demasiado pequeña.")
                return
            if kind == "ocr":
                self._run_ocr(region)
            else:
                self._run_lens(region)
            return

        if not self._drawing:
            return

        self._drawing = False

        if self.current_tool == "eraser_brush":
            if not self._brush_points or pos != self._brush_points[-1]:
                self._brush_points.append(pos)
            if len(self._brush_points) >= 2:
                self._execute(RegionEditCommand(
                    tool="eraser_brush",
                    params={"points": list(self._brush_points)},
                    editor=self.editor))
                self._set_status("Zona borrada con relleno inteligente.")
            self._brush_points = []
            return

        if self.current_tool == "eraser_lasso":
            self._lasso_points.append(pos)
            if len(self._lasso_points) >= 3:
                self._execute(RegionEditCommand(
                    tool="eraser_lasso",
                    params={"points": list(self._lasso_points)},
                    editor=self.editor))
                self._set_status("Zona borrada con relleno inteligente.")
            self._lasso_points = []
            return

        start, end = self._drag_start, pos
        self._drag_start = None
        self._drag_end = None
        if start is None:
            return

        moved = abs(start[0] - end[0]) + abs(start[1] - end[1])
        if moved < 2:
            self._refresh_canvas()
            return

        if self.current_tool in ("arrow", "rectangle", "highlighter"):
            self._execute(DrawCommand(
                tool=self.current_tool,
                params={"start": start, "end": end},
                editor=self.editor))
        elif self.current_tool == "blur":
            self._execute(RegionEditCommand(
                tool="blur",
                params={"start": start, "end": end},
                editor=self.editor))
        elif self.current_tool == "pixelate":
            self._execute(PixelateCommand(
                params={"start": start, "end": end,
                        "block_size": self.editor.pixelate_block_size},
                editor=self.editor))
            ToastNotification.show_success(self, "▦ Área pixelada")

    # ------------------------------------------------------------------
    # Previews
    # ------------------------------------------------------------------
    def _preview_shape(self):
        if not self._drag_start or not self._drag_end:
            return
        preview = self.editor.current_image.copy()
        if self.current_tool == "arrow":
            self.editor.draw_arrow(
                preview, self._drag_start, self._drag_end)
        elif self.current_tool == "rectangle":
            self.editor.draw_rectangle(
                preview, self._drag_start, self._drag_end)
        elif self.current_tool == "blur":
            self.editor.apply_blur(preview, self._drag_start, self._drag_end)
        elif self.current_tool == "highlighter":
            self.editor.draw_highlighter(
                preview, self._drag_start, self._drag_end)
        elif self.current_tool == "pixelate":
            self.editor.apply_pixelate(
                preview, self._drag_start, self._drag_end,
                self.editor.pixelate_block_size)
        self.canvas.set_image(preview)

    def _preview_crop(self):
        if not self._crop_start or not self._crop_end:
            return
        original = self.editor.current_image
        x1, y1 = self._crop_start
        x2, y2 = self._crop_end
        x1, x2 = sorted((x1, x2))
        y1, y2 = sorted((y1, y2))

        h, w = original.shape[:2]
        x1, x2 = max(0, x1), min(w, x2)
        y1, y2 = max(0, y1), min(h, y2)

        preview = original.copy()
        dark = np.zeros_like(preview)
        preview = cv2.addWeighted(dark, 0.45, preview, 0.55, 0)
        preview[y1:y2, x1:x2] = original[y1:y2, x1:x2]
        cv2.rectangle(preview, (x1, y1), (x2, y2), (255, 255, 255), 2)

        handle = 6
        for cx, cy in ((x1, y1), (x2, y1), (x1, y2), (x2, y2)):
            cv2.rectangle(preview, (cx - handle, cy - handle),
                          (cx + handle, cy + handle), (255, 255, 255), -1)

        label = f"{max(0, x2 - x1)} x {max(0, y2 - y1)}"
        ty = y1 - 10 if y1 > 25 else y2 + 22
        cv2.putText(preview, label, (x1 + 4, ty),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2,
                    cv2.LINE_AA)
        self.canvas.set_image(preview)

    def _preview_brush(self):
        if len(self._brush_points) < 2:
            return
        preview = self.editor.current_image.copy()
        for i in range(len(self._brush_points) - 1):
            cv2.line(preview, self._brush_points[i],
                     self._brush_points[i + 1],
                     (0, 0, 255), self.editor.eraser_brush_size, cv2.LINE_AA)
        self.canvas.set_image(preview)

    def _preview_lasso(self):
        if len(self._lasso_points) < 2:
            return
        preview = self.editor.current_image.copy()
        for i in range(len(self._lasso_points) - 1):
            cv2.line(preview, self._lasso_points[i],
                     self._lasso_points[i + 1],
                     (0, 255, 0), 2, cv2.LINE_AA)
        if len(self._lasso_points) > 2:
            cv2.line(preview, self._lasso_points[-1],
                     self._lasso_points[0], (0, 255, 0), 2, cv2.LINE_AA)
        self.canvas.set_image(preview)

    def _preview_selection(self):
        if not self._selection_start or not self._selection_end:
            return
        preview = self.editor.current_image.copy()
        x1, y1 = self._selection_start
        x2, y2 = self._selection_end
        color = (255, 165, 0) if self._selection_kind == "ocr" else (255, 0, 255)
        label = "OCR" if self._selection_kind == "ocr" else "LENS"
        cv2.rectangle(preview, (x1, y1), (x2, y2), color, 3)
        cv2.putText(preview, label,
                    (min(x1, x2) + 5, max(20, min(y1, y2) - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)
        self.canvas.set_image(preview)

    def _selection_region(self):
        if not self._selection_start or not self._selection_end:
            return None
        x1, y1 = self._selection_start
        x2, y2 = self._selection_end
        region = (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
        if region[2] - region[0] < 10 or region[3] - region[1] < 10:
            return None
        return region

    # ------------------------------------------------------------------
    # Crop
    # ------------------------------------------------------------------
    def _apply_crop(self):
        if not self._crop_start or not self._crop_end:
            self._cancel_crop()
            return

        x1, y1 = self._crop_start
        x2, y2 = self._crop_end
        x1, x2 = sorted((x1, x2))
        y1, y2 = sorted((y1, y2))

        if x2 - x1 < CROP_MIN_SIZE or y2 - y1 < CROP_MIN_SIZE:
            ToastNotification.show_warning(
                self,
                f"Área muy pequeña. Mínimo: {CROP_MIN_SIZE}×"
                f"{CROP_MIN_SIZE}px")
            self._cancel_crop()
            return

        self._execute(CropCommand(
            crop_region=(x1, y1, x2, y2),
            original_image=self.editor.current_image))
        width, height = x2 - x1, y2 - y1
        self._cancel_crop()
        self._set_status(f"Imagen recortada a {width}×{height}.")
        ToastNotification.show_success(
            self, f"✂️ Recortado a {width}×{height} (Ctrl+Z para deshacer)")

    def _cancel_crop(self):
        self._crop_active = False
        self._crop_start = None
        self._crop_end = None
        self._refresh_canvas()

    # ------------------------------------------------------------------
    # New tools
    # ------------------------------------------------------------------
    def _pick_color_at(self, coords):
        x, y = coords
        h, w = self.editor.current_image.shape[:2]
        if x < 0 or x >= w or y < 0 or y >= h:
            return
        pixel = self.editor.current_image[y, x]
        b, g, r = int(pixel[0]), int(pixel[1]), int(pixel[2])
        color_hex = f"#{r:02x}{g:02x}{b:02x}"
        self.editor.color = color_hex
        self.current_color = color_hex
        self.toolbar.set_color(color_hex, emit=False)
        self.toolbar.update_eyedropper_preview(color_hex)
        ToastNotification.show_info(
            self, f"💉 Color seleccionado: {color_hex} (RGB: {r},{g},{b})")

    def _add_number_at(self, coords):
        number = self.editor.get_next_number()
        self._execute(NumberMarkerCommand(
            position=coords, number=number, editor=self.editor))
        self.editor.set_numbering_counter(number + 1)
        self.toolbar.update_numbering_label(self.editor.get_next_number())
        ToastNotification.show_success(self, f"🔢 Número {number} agregado")

    def _on_numbering_reset(self):
        self.editor.reset_numbering()
        self.toolbar.reset_numbering()
        ToastNotification.show_info(self, "🔢 Contador reiniciado a 1")

    # ------------------------------------------------------------------
    # Text
    # ------------------------------------------------------------------
    def _ask_text(self, pos):
        text, accepted = QInputDialog.getMultiLineText(
            self, "Agregar texto", "Escribe el texto:", "")
        if accepted and text.strip():
            self._execute(DrawCommand(
                tool="text",
                params={"position": pos, "text": text},
                editor=self.editor))
            self._set_status("Texto agregado.")
            ToastNotification.show_success(self, "✏️ Texto agregado")

    # ------------------------------------------------------------------
    # OCR
    # ------------------------------------------------------------------
    def _hint_ocr_region(self):
        self.toolbar.select_tool("ocr")
        self._set_status("Arrastra sobre la imagen para seleccionar la región "
                         "con texto y ejecutar OCR.")

    def _hint_lens_region(self):
        self.toolbar.select_tool("lens")
        self._set_status("Arrastra sobre la imagen para seleccionar la región "
                         "a analizar.")

    def _run_ocr(self, region=None):
        if self.ocr_worker is not None and self.ocr_worker.isRunning():
            self._set_status("Ya hay un OCR en curso...")
            return
        self.right_widget.show()
        self.vision_panel.hide()
        self.ocr_panel.show()
        self.ocr_panel.set_loading()

        self.loading_overlay.show_loading(
            title="🔍 Procesando OCR",
            message="Inicializando motor de reconocimiento...",
            cancellable=False,
            show_progress=False)

        self.ocr_worker = OCRWorker(
            self.ocr_engine, self.editor.current_image, region)
        self._track_worker(self.ocr_worker)
        self.ocr_worker.result_ready.connect(self._on_ocr_finished)
        self.ocr_worker.start()

    def _on_ocr_finished(self, result):
        self.loading_overlay.hide_loading()
        self.ocr_worker = None
        self.ocr_result = result
        self.ocr_panel.set_ocr_results(result)
        has_text = bool(result.get("success") and result.get("texts"))
        self.toolbar.enable_translate_button(has_text)

        if has_text:
            self._execute(OCRDrawCommand(
                ocr_result=result,
                original_image=self.editor.current_image,
                engine=self.ocr_engine))
            count = len(result["texts"])
            self._set_status(f"OCR completado: {count} textos reconocidos.")
            ToastNotification.show_success(
                self, f"OCR completado: {count} textos detectados")
        elif not result.get("success"):
            self._set_status(f"OCR falló: {result.get('error')}")
            ToastNotification.show_error(
                self, f"Error en OCR: {result.get('error')}")
        else:
            self._set_status("OCR completado: no se detectó texto.")
            ToastNotification.show_info(
                self, "No se detectó texto en la imagen")

    def _on_ocr_clear(self):
        self.ocr_result = None
        self.toolbar.enable_translate_button(False)

    def _close_ocr_panel(self):
        self.ocr_panel.hide()
        self.toolbar.enable_translate_button(False)
        if self.vision_panel.isHidden():
            self.right_widget.hide()

    def _copy_ocr_original(self, text):
        QApplication.clipboard().setText(text)
        ToastNotification.show_success(
            self, f"📋 Texto original copiado ({len(text)} caracteres)")

    # ------------------------------------------------------------------
    # Translation
    # ------------------------------------------------------------------
    def _translate(self, ocr_lang, target_lang):
        if not self.ocr_result or not self.ocr_result.get("texts"):
            ToastNotification.show_warning(
                self, "Primero ejecuta OCR para detectar texto")
            return
        if (self.translation_worker is not None
                and self.translation_worker.isRunning()):
            self._set_status("Ya hay una traducción en curso...")
            return

        target_name = TRANSLATION_LANGUAGES.get(target_lang, target_lang)
        self.ocr_panel.set_translation_loading(target_name)

        self.loading_overlay.show_loading(
            title="🌐 Traduciendo",
            message=f"Traduciendo a {target_name}...",
            cancellable=False,
            show_progress=False)

        # Auto-detect is more reliable than trusting the OCR language combo.
        source = OCR_TO_TRANSLATE_CODE.get(ocr_lang, "auto")
        source = "auto"

        texts = [item["text"] for item in self.ocr_result["texts"]]
        self.translation_worker = TranslationWorker(
            self.translator, texts, source, target_lang)
        self._track_worker(self.translation_worker)
        self.translation_worker.result_ready.connect(
            lambda result: self._on_translation_finished(
                result, target_lang, target_name))
        self.translation_worker.start()
        self._set_status(
            f"Traduciendo {len(texts)} fragmentos a {target_name}...")

    def _on_translation_finished(self, result, target_lang, target_name):
        self.loading_overlay.hide_loading()
        self.translation_worker = None
        self.ocr_panel.set_translation_results(result, target_name)
        if result.get("success") and result.get("detected_lang"):
            self.ocr_panel.set_detected_language(result["detected_lang"])
        if result.get("success"):
            self._set_status(f"Traducción a {target_name} completada.")
            ToastNotification.show_success(
                self, f"Traducción completada a {target_name}")
        else:
            self._set_status(f"Error de traducción: {result.get('error')}")
            ToastNotification.show_error(
                self, f"Error en traducción: {result.get('error')}")

    def _copy_ocr_translation(self, text):
        QApplication.clipboard().setText(text)
        ToastNotification.show_success(
            self, f"📋 Traducción copiada ({len(text)} caracteres)")

    # ------------------------------------------------------------------
    # Vision / Lens
    # ------------------------------------------------------------------
    def _run_lens(self, region=None):
        if self.vision_worker is not None and self.vision_worker.isRunning():
            self._set_status("Ya hay un análisis en curso...")
            return

        self.right_widget.show()
        self.ocr_panel.hide()
        self.vision_panel.show()
        self.vision_panel.set_loading()

        self.loading_overlay.show_loading(
            title="🔎 Análisis visual",
            message="Cargando modelos de IA...\n"
                    "(La primera vez puede tardar y descargar datos)",
            cancellable=False,
            show_progress=False)

        if region:
            x1, y1, x2, y2 = region
            analysis_image = self.editor.current_image[y1:y2, x1:x2].copy()
        else:
            analysis_image = self.editor.current_image

        self.vision_worker = VisionWorker(self.vision_engine, analysis_image)
        self._track_worker(self.vision_worker)
        self.vision_worker.result_ready.connect(
            lambda result: self._on_lens_finished(result, region))
        self.vision_worker.start()
        self._set_status("Analizando imagen con IA...")

    def _on_lens_finished(self, result, region):
        self.loading_overlay.hide_loading()
        self.vision_worker = None

        ocr_text = None
        if self.ocr_result and self.ocr_result.get("success"):
            ocr_text = self.ocr_result.get("full_text") or None

        self.vision_panel.set_results(result, ocr_text)
        queries = self.vision_engine.generate_search_queries(result, ocr_text)
        if queries:
            self.vision_panel.set_search_suggestions(
                self.vision_engine.generate_search_urls(queries))

        detection = result.get("detection", {})
        total_objects = len(detection.get("objects", []))
        total_labels = len(result.get("classification", {}).get("labels", []))

        if detection.get("success") and detection.get("objects"):
            shifted = self._shift_detection(detection, region)
            self._execute(VisionDrawCommand(
                detection_result=shifted,
                original_image=self.editor.current_image,
                engine=self.vision_engine))
            self._set_status(
                f"Análisis completado: {total_objects} objetos.")
        elif not result.get("success"):
            self._set_status(
                "Análisis no disponible (revisa las dependencias de IA).")
        else:
            self._set_status("Análisis completado.")

        if total_objects or total_labels:
            ToastNotification.show_success(
                self,
                f"Análisis completado: {total_objects} objetos, "
                f"{total_labels} clasificaciones")
        elif result.get("success"):
            ToastNotification.show_info(
                self, "No se detectaron objetos en la imagen")

    @staticmethod
    def _shift_detection(detection, region):
        """Offset boxes when the analysis was performed on a crop."""
        if not region:
            return detection
        x1, y1 = region[0], region[1]
        shifted = {"success": detection.get("success"), "objects": []}
        for obj in detection.get("objects", []):
            bbox = dict(obj["bbox"])
            bbox["x1"] += x1
            bbox["x2"] += x1
            bbox["y1"] += y1
            bbox["y2"] += y1
            shifted["objects"].append({**obj, "bbox": bbox})
        return shifted

    def _close_vision_panel(self):
        self.vision_panel.hide()
        if self.ocr_panel.isHidden():
            self.right_widget.hide()

    def _on_vision_clear(self):
        pass

    # ------------------------------------------------------------------
    # Background removal
    # ------------------------------------------------------------------
    def _remove_background(self):
        if (self.remove_bg_worker is not None
                and self.remove_bg_worker.isRunning()):
            self._set_status("Ya hay un procesamiento en curso...")
            return

        self.loading_overlay.show_loading(
            title="🎭 Eliminando fondo",
            message="Cargando modelo de IA...\nEsto puede tardar unos segundos.",
            cancellable=False,
            show_progress=False)

        self.remove_bg_worker = RemoveBackgroundWorker(
            self.editor, self.editor.current_image)
        self._track_worker(self.remove_bg_worker)
        self.remove_bg_worker.result_ready.connect(
            self._on_remove_bg_finished)
        self.remove_bg_worker.start()
        self._set_status("Eliminando fondo con IA...")

    def _on_remove_bg_finished(self, result):
        self.loading_overlay.hide_loading()
        self.remove_bg_worker = None
        if not result.get("success"):
            self._set_status("No se pudo eliminar el fondo.")
            ToastNotification.show_error(
                self, f"Error al eliminar fondo: {result.get('error')}")
            return
        self._execute(ReplaceImageCommand(
            result_image=result["image"],
            original_image=self.editor.current_image))
        self._set_status("Fondo eliminado (reemplazado por blanco).")
        ToastNotification.show_success(
            self, "Fondo eliminado correctamente")

    # ------------------------------------------------------------------
    # General actions
    # ------------------------------------------------------------------
    def _undo(self):
        previous = self.history.undo(self.editor.current_image)
        if previous is None:
            self._set_status("Nada que deshacer.")
            ToastNotification.show_info(self, "Nada que deshacer")
            return
        self.editor.current_image = previous
        self._refresh_canvas()
        self._set_status(
            f"Deshecho. Historial: "
            f"{self.history.get_memory_usage_mb()['total_mb']:.1f} MB")
        ToastNotification.show_info(self, "↩ Deshecho")

    def _redo(self):
        nxt = self.history.redo(self.editor.current_image)
        if nxt is None:
            self._set_status("Nada que rehacer.")
            ToastNotification.show_info(self, "Nada que rehacer")
            return
        self.editor.current_image = nxt
        self._refresh_canvas()
        self._set_status(
            f"Rehecho. Historial: "
            f"{self.history.get_memory_usage_mb()['total_mb']:.1f} MB")
        ToastNotification.show_info(self, "↪ Rehecho")

    def _save(self):
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"quicksnap_{timestamp}.png"
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar captura",
            str(SCREENSHOTS_DIR / default_name),
            "PNG (*.png);;JPEG (*.jpg *.jpeg)")
        if not path:
            return
        if not os.path.splitext(path)[1]:
            path += ".png"
        try:
            self.saved_path = capture.save_screenshot(
                self.editor.current_image, path)
            self._set_status(f"Guardado en: {self.saved_path}")
            ToastNotification.show_success(
                self, f"💾 Guardado: {os.path.basename(self.saved_path)}")
        except Exception as exc:  # noqa: BLE001
            ToastNotification.show_error(
                self, f"No se pudo guardar: {exc}")

    def _copy_to_clipboard(self):
        QApplication.clipboard().setImage(
            numpy_to_qimage(self.editor.current_image))
        self._set_status("Imagen copiada al portapapeles.")
        ToastNotification.show_info(
            self, "📋 Imagen copiada al portapapeles")

    # ------------------------------------------------------------------
    # Drag & drop
    # ------------------------------------------------------------------
    @staticmethod
    def _is_image_path(path):
        return os.path.splitext(path)[1].lower() in (
            ".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff")

    def dragEnterEvent(self, event):  # noqa: N802
        urls = event.mimeData().urls()
        if urls and any(
                url.isLocalFile() and self._is_image_path(url.toLocalFile())
                for url in urls):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dropEvent(self, event):  # noqa: N802
        for url in event.mimeData().urls():
            if not url.isLocalFile():
                continue
            path = url.toLocalFile()
            if not self._is_image_path(path):
                continue
            try:
                data = np.fromfile(path, dtype=np.uint8)
                image = cv2.imdecode(data, cv2.IMREAD_COLOR)
            except Exception:  # noqa: BLE001
                image = None
            if image is None:
                ToastNotification.show_error(
                    self, f"No se pudo abrir: {os.path.basename(path)}")
                return
            self.editor = ImageEditor(image)
            self.history.reset(self.editor.current_image)
            self.saved_path = path
            self.ocr_result = None
            self._cancel_interaction()
            self.toolbar.enable_translate_button(False)
            self._set_status(f"Imagen cargada: {os.path.basename(path)}")
            ToastNotification.show_success(
                self, f"Imagen cargada: {os.path.basename(path)}")
            event.acceptProposedAction()
            return
        super().dropEvent(event)

    # ------------------------------------------------------------------
    # Keyboard
    # ------------------------------------------------------------------
    def eventFilter(self, obj, event):  # noqa: N802
        if (obj is self.canvas
                and event.type() == QEvent.Type.KeyPress
                and event.modifiers() == Qt.KeyboardModifier.NoModifier):
            tool = TOOL_SHORTCUTS.get(event.text().lower())
            if tool:
                self.toolbar.select_tool(tool)
                return True
        return super().eventFilter(obj, event)

    def _handle_escape(self):
        if (self._selection_kind or self._drawing or self._crop_active):
            self._cancel_interaction()
            self._set_status("Operación cancelada.")
        else:
            self.close()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self._handle_escape()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):  # noqa: N802
        # Workers are tracked globally and disconnect automatically when this
        # window is destroyed, so closing never leaves dangling threads.
        if hasattr(self, "loading_overlay"):
            self.loading_overlay.hide_loading()
        super().closeEvent(event)
