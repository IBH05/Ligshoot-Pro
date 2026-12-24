"""
OCR Results Panel
Shows recognized text and its translation side by side.
"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QSplitter, QTextEdit, QVBoxLayout, QWidget,
)


class OCRPanel(QWidget):
    """Side panel for OCR results and translations."""

    copy_original_requested = pyqtSignal(str)
    copy_translation_requested = pyqtSignal(str)
    close_requested = pyqtSignal()
    clear_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setFixedWidth(400)
        self.ocr_result = None
        self.translation_result = None
        self._init_ui()

    # ------------------------------------------------------------------
    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("🔍 OCR & Traducción")
        title.setStyleSheet("font-size: 16px; font-weight: bold; color: #2c3e50;")
        header.addWidget(title)
        header.addStretch()

        close_btn = QPushButton("✖")
        close_btn.setFixedSize(30, 30)
        close_btn.setStyleSheet(
            "QPushButton { background-color: #e74c3c; color: white;"
            " border-radius: 15px; font-weight: bold; }"
            "QPushButton:hover { background-color: #c0392b; }")
        close_btn.clicked.connect(self.close_requested.emit)
        header.addWidget(close_btn)
        layout.addLayout(header)

        self.stats_label = QLabel("Esperando OCR...")
        self.stats_label.setWordWrap(True)
        self.stats_label.setStyleSheet("font-size: 11px; color: #7f8c8d;")
        layout.addWidget(self.stats_label)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self._build_original_section())
        splitter.addWidget(self._build_translation_section())
        splitter.setSizes([300, 300])
        layout.addWidget(splitter, stretch=1)

        clear_btn = QPushButton("🗑 Limpiar")
        clear_btn.setFixedHeight(34)
        clear_btn.setStyleSheet(
            "QPushButton { background-color: #95a5a6; color: white;"
            " font-size: 12px; font-weight: bold; border-radius: 5px; }"
            "QPushButton:hover { background-color: #7f8c8d; }")
        clear_btn.clicked.connect(self._on_clear)
        layout.addWidget(clear_btn)

    def _build_original_section(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        label = QLabel("📝 Texto original")
        label.setStyleSheet("font-size: 12px; font-weight: bold; color: #34495e;")
        layout.addWidget(label)

        self.detected_lang_label = QLabel("")
        self.detected_lang_label.setStyleSheet(
            "font-size: 10px; color: #7f8c8d; font-style: italic;")
        layout.addWidget(self.detected_lang_label)

        self.original_text = QTextEdit()
        self.original_text.setReadOnly(True)
        self.original_text.setFont(QFont("Consolas", 10))
        self.original_text.setStyleSheet(
            "QTextEdit { background-color: #ecf0f1; border: 2px solid #bdc3c7;"
            " border-radius: 5px; padding: 8px; color: #2c3e50; }")
        layout.addWidget(self.original_text, stretch=1)

        self.copy_original_btn = QPushButton("📋 Copiar original")
        self.copy_original_btn.setFixedHeight(30)
        self.copy_original_btn.setStyleSheet(
            "QPushButton { background-color: #3498db; color: white;"
            " font-size: 11px; font-weight: bold; border-radius: 5px; }"
            "QPushButton:hover { background-color: #2980b9; }"
            "QPushButton:disabled { background-color: #95a5a6; }")
        self.copy_original_btn.clicked.connect(self._on_copy_original)
        self.copy_original_btn.setEnabled(False)
        layout.addWidget(self.copy_original_btn)
        return widget

    def _build_translation_section(self):
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)

        label = QLabel("🌐 Traducción")
        label.setStyleSheet("font-size: 12px; font-weight: bold; color: #16a085;")
        layout.addWidget(label)

        self.target_lang_label = QLabel("")
        self.target_lang_label.setStyleSheet(
            "font-size: 10px; color: #7f8c8d; font-style: italic;")
        layout.addWidget(self.target_lang_label)

        self.translation_text = QTextEdit()
        self.translation_text.setReadOnly(True)
        self.translation_text.setFont(QFont("Consolas", 10))
        self.translation_text.setStyleSheet(
            "QTextEdit { background-color: #e8f8f5; border: 2px solid #a3e4d7;"
            " border-radius: 5px; padding: 8px; color: #145a32; }")
        layout.addWidget(self.translation_text, stretch=1)

        self.copy_translation_btn = QPushButton("📋 Copiar traducción")
        self.copy_translation_btn.setFixedHeight(30)
        self.copy_translation_btn.setStyleSheet(
            "QPushButton { background-color: #16a085; color: white;"
            " font-size: 11px; font-weight: bold; border-radius: 5px; }"
            "QPushButton:hover { background-color: #138d75; }"
            "QPushButton:disabled { background-color: #95a5a6; }")
        self.copy_translation_btn.clicked.connect(self._on_copy_translation)
        self.copy_translation_btn.setEnabled(False)
        layout.addWidget(self.copy_translation_btn)
        return widget

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _on_copy_original(self):
        text = self.original_text.toPlainText()
        if text:
            self.copy_original_requested.emit(text)

    def _on_copy_translation(self):
        text = self.translation_text.toPlainText()
        if text:
            self.copy_translation_requested.emit(text)

    def _on_clear(self):
        self.original_text.clear()
        self.translation_text.clear()
        self.stats_label.setText("Panel limpiado")
        self.detected_lang_label.setText("")
        self.target_lang_label.setText("")
        self.copy_original_btn.setEnabled(False)
        self.copy_translation_btn.setEnabled(False)
        self.ocr_result = None
        self.translation_result = None
        self.clear_requested.emit()

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------
    def set_ocr_results(self, ocr_result):
        self.ocr_result = ocr_result
        if not ocr_result.get("success"):
            self.original_text.setPlainText(
                f"❌ Error: {ocr_result.get('error', 'desconocido')}")
            self.stats_label.setText("OCR falló")
            self.copy_original_btn.setEnabled(False)
            return

        texts = ocr_result.get("texts", [])
        if not texts:
            self.original_text.setPlainText("(No se detectó texto en la imagen)")
            self.stats_label.setText("0 textos encontrados")
            self.copy_original_btn.setEnabled(False)
            return

        lines = [f"[{i}] {item['text']}  ({item['confidence']:.0%})"
                 for i, item in enumerate(texts, 1)]
        self.original_text.setPlainText("\n".join(lines))
        avg = sum(t["confidence"] for t in texts) / len(texts)
        self.stats_label.setText(
            f"✅ {len(texts)} textos | Confianza media: {avg:.0%}")
        self.copy_original_btn.setEnabled(True)
        self.translation_text.clear()
        self.copy_translation_btn.setEnabled(False)
        self.target_lang_label.setText("")

    def set_translation_loading(self, target_lang_name):
        self.translation_text.setPlainText(f"⏳ Traduciendo a {target_lang_name}...")
        self.target_lang_label.setText(f"→ {target_lang_name}")
        self.copy_translation_btn.setEnabled(False)

    def set_translation_results(self, translation_result, target_lang_name):
        self.translation_result = translation_result
        if not translation_result.get("success"):
            self.translation_text.setPlainText(
                f"❌ Error: {translation_result.get('error', 'desconocido')}")
            self.copy_translation_btn.setEnabled(False)
            return
        translations = translation_result.get("translations", [])
        if not translations:
            self.translation_text.setPlainText("(Sin traducción)")
            self.copy_translation_btn.setEnabled(False)
            return
        lines = [f"[{i}] {text}" for i, text in enumerate(translations, 1)]
        self.translation_text.setPlainText("\n".join(lines))
        self.target_lang_label.setText(f"→ {target_lang_name}")
        self.copy_translation_btn.setEnabled(True)

    def set_detected_language(self, lang_code):
        self.detected_lang_label.setText(
            f"(detectado: {lang_code})" if lang_code else "")

    def set_loading(self):
        self.original_text.setPlainText("⏳ Procesando OCR...")
        self.translation_text.clear()
        self.stats_label.setText("Inicializando motor OCR...")
        self.copy_original_btn.setEnabled(False)
        self.copy_translation_btn.setEnabled(False)
