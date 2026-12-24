"""
Vision Analysis Panel
Shows AI classification/detection results and web search suggestions.
"""

import webbrowser

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)


class VisionPanel(QWidget):
    """Side panel for vision analysis results."""

    close_requested = pyqtSignal()
    clear_requested = pyqtSignal()
    search_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setFixedWidth(400)
        self.search_buttons = []
        self._init_ui()

    # ------------------------------------------------------------------
    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QWidget()
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)

        title = QLabel("🔎 Análisis visual")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #2c3e50;")
        header_layout.addWidget(title)
        layout.addWidget(header)

        top_row = QWidget()
        top_layout = QVBoxLayout(top_row)
        top_layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.stats_label = QLabel("Esperando análisis...")
        self.stats_label.setStyleSheet("font-size: 11px; color: #7f8c8d;")
        row.addWidget(self.stats_label)
        row.addStretch()
        close_btn = QPushButton("✖")
        close_btn.setFixedSize(28, 28)
        close_btn.setStyleSheet(
            "QPushButton { background-color: #e74c3c; color: white;"
            " border-radius: 14px; font-weight: bold; }"
            "QPushButton:hover { background-color: #c0392b; }")
        close_btn.clicked.connect(self.close_requested.emit)
        row.addWidget(close_btn)
        top_layout.addLayout(row)
        layout.addWidget(top_row)

        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setStyleSheet("QScrollArea { border: none; }")

        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(10)

        self.placeholder_label = QLabel(
            "Usa 🔎 Analizar imagen para identificar\n"
            "objetos y contenido en la imagen.")
        self.placeholder_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder_label.setWordWrap(True)
        self.placeholder_label.setStyleSheet(
            "font-size: 12px; color: #95a5a6; padding: 30px;")
        self.content_layout.addWidget(self.placeholder_label)
        self.content_layout.addStretch()

        scroll_area.setWidget(content)
        layout.addWidget(scroll_area, stretch=1)

        clear_btn = QPushButton("🗑 Limpiar")
        clear_btn.setFixedHeight(34)
        clear_btn.setStyleSheet(
            "QPushButton { background-color: #95a5a6; color: white;"
            " font-size: 12px; font-weight: bold; border-radius: 5px; }"
            "QPushButton:hover { background-color: #7f8c8d; }")
        clear_btn.clicked.connect(self._on_clear)
        layout.addWidget(clear_btn)

    # ------------------------------------------------------------------
    def _clear_content(self, keep_placeholder=True):
        while self.content_layout.count() > 0:
            item = self.content_layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget is not self.placeholder_label:
                widget.deleteLater()
        self.search_buttons = []
        if keep_placeholder:
            self.placeholder_label.show()
            self.content_layout.addWidget(self.placeholder_label)
            self.content_layout.addStretch()

    def _on_clear(self):
        self._clear_content()
        self.placeholder_label.setText(
            "Usa 🔎 Analizar imagen para identificar\n"
            "objetos y contenido en la imagen.")
        self.stats_label.setText("Panel limpiado")
        self.clear_requested.emit()

    def set_loading(self):
        self._clear_content()
        self.placeholder_label.setText(
            "⏳ Analizando imagen con IA...\nEsto puede tardar unos segundos.")
        self.stats_label.setText("Cargando modelos de IA...")

    # ------------------------------------------------------------------
    def set_results(self, analysis_result, ocr_text=None):
        self._clear_content()
        classification = analysis_result.get("classification", {})
        detection = analysis_result.get("detection", {})
        objects = detection.get("objects", []) if detection.get("success") else []
        labels = classification.get("labels", []) if classification.get("success") else []
        self.stats_label.setText(
            f"✅ {len(objects)} objetos | {len(labels)} clasificaciones")

        if labels:
            self._add_section("🏷 Clasificación de imagen")
            for item in labels:
                self._add_result_item(
                    f"• {item['label']}",
                    f"{item['score']:.1%} confianza", "#3498db")

        if objects:
            self._add_section("📦 Objetos detectados")
            for obj in objects:
                bbox = obj["bbox"]
                bbox_text = (f"[{bbox['x1']:.0f},{bbox['y1']:.0f}] → "
                             f"[{bbox['x2']:.0f},{bbox['y2']:.0f}]")
                self._add_result_item(
                    f"• {obj['label']}",
                    f"{obj['score']:.1%} | {bbox_text}", "#e74c3c")

        if ocr_text and ocr_text.strip():
            self._add_section("📝 Texto detectado (OCR)")
            display = ocr_text[:200] + "..." if len(ocr_text) > 200 else ocr_text
            ocr_label = QLabel(display)
            ocr_label.setWordWrap(True)
            ocr_label.setFont(QFont("Consolas", 9))
            ocr_label.setStyleSheet(
                "background-color: #ecf0f1; padding: 8px;"
                " border-radius: 5px; color: #2c3e50;")
            self.content_layout.addWidget(ocr_label)

        errors = []
        if not classification.get("success") and classification.get("error"):
            errors.append(f"Clasificación: {classification['error']}")
        if not detection.get("success") and detection.get("error"):
            errors.append(f"Detección: {detection['error']}")
        if errors:
            self._add_section("⚠️ Avisos")
            for error in errors:
                self._add_result_item("• No disponible", error, "#e67e22")

        if not labels and not objects and not errors:
            self._add_section("Sin resultados")
            self._add_result_item(
                "• No se detectó contenido reconocible", "", "#7f8c8d")

        self.content_layout.addStretch()

    def set_search_suggestions(self, search_urls):
        if not search_urls:
            return
        self._add_section("🌐 Buscar en la web")
        for item in search_urls:
            btn = QPushButton(f"🔍 {item['query']}")
            btn.setFixedHeight(34)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet(
                "QPushButton { background-color: #16a085; color: white;"
                " font-size: 11px; font-weight: bold; border-radius: 5px;"
                " text-align: left; padding-left: 10px; }"
                "QPushButton:hover { background-color: #138d75; }")
            btn.clicked.connect(lambda _checked, u=item["url"]: self._open_url(u))
            self.content_layout.addWidget(btn)
            self.search_buttons.append(btn)

    # ------------------------------------------------------------------
    def _add_section(self, title):
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        separator.setFrameShadow(QFrame.Shadow.Sunken)
        self.content_layout.addWidget(separator)
        label = QLabel(title)
        label.setStyleSheet(
            "font-size: 13px; font-weight: bold; color: #34495e; padding-top: 5px;")
        self.content_layout.addWidget(label)

    def _add_result_item(self, title, subtitle, color="#2c3e50"):
        item_widget = QWidget()
        layout = QVBoxLayout(item_widget)
        layout.setContentsMargins(5, 3, 5, 3)
        layout.setSpacing(2)
        title_label = QLabel(title)
        title_label.setWordWrap(True)
        title_label.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {color};")
        layout.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setWordWrap(True)
            subtitle_label.setStyleSheet("font-size: 10px; color: #7f8c8d;")
            layout.addWidget(subtitle_label)
        self.content_layout.addWidget(item_widget)

    def _open_url(self, url):
        webbrowser.open(url)
        print(f"🌐 Abriendo: {url}")
        self.search_requested.emit(url)
