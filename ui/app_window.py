"""
Main Application Window
Dashboard with quick actions and usage information.
"""

from PyQt6.QtCore import QUrl, Qt, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QGroupBox, QHBoxLayout, QLabel, QMainWindow, QPushButton, QVBoxLayout,
    QWidget,
)

from config import APP_NAME, APP_VERSION, SCREENSHOTS_DIR, WINDOW_TITLE
from core.capture import capture


class AppWindow(QMainWindow):
    """Main dashboard window."""

    capture_requested = pyqtSignal()
    edit_last_requested = pyqtSignal()
    gallery_requested = pyqtSignal()
    quit_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{WINDOW_TITLE} {APP_VERSION}")
        self.setFixedSize(620, 500)
        self._init_ui()

    # ------------------------------------------------------------------
    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setSpacing(14)
        layout.setContentsMargins(24, 22, 24, 22)

        header = QLabel(APP_NAME)
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.setStyleSheet(
            "font-size: 34px; font-weight: bold; color: #2c3e50; padding: 4px;")
        layout.addWidget(header)

        subtitle = QLabel("Captura, edición, OCR y análisis visual con IA")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet(
            "font-size: 12px; color: #7f8c8d; font-style: italic;")
        layout.addWidget(subtitle)

        self.counter_label = QLabel()
        self.counter_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.counter_label.setStyleSheet("font-size: 11px; color: #95a5a6;")
        layout.addWidget(self.counter_label)
        self._update_counter()

        layout.addSpacing(6)

        actions = QGroupBox("Acciones rápidas")
        actions_layout = QHBoxLayout(actions)
        actions_layout.setSpacing(10)

        capture_btn = QPushButton("📸 Capturar ahora")
        capture_btn.setFixedHeight(52)
        capture_btn.setStyleSheet(
            "QPushButton { background-color: #27ae60; color: white;"
            " font-size: 12px; font-weight: bold; border-radius: 6px; }"
            "QPushButton:hover { background-color: #229954; }")
        capture_btn.clicked.connect(self.capture_requested.emit)
        actions_layout.addWidget(capture_btn)

        edit_btn = QPushButton("🖼 Editar última")
        edit_btn.setFixedHeight(52)
        edit_btn.setStyleSheet(
            "QPushButton { background-color: #3498db; color: white;"
            " font-size: 12px; font-weight: bold; border-radius: 6px; }"
            "QPushButton:hover { background-color: #2980b9; }")
        edit_btn.clicked.connect(self.edit_last_requested.emit)
        actions_layout.addWidget(edit_btn)

        gallery_btn = QPushButton("🖼️ Galería")
        gallery_btn.setFixedHeight(52)
        gallery_btn.setStyleSheet(
            "QPushButton { background-color: #9b59b6; color: white;"
            " font-size: 12px; font-weight: bold; border-radius: 6px; }"
            "QPushButton:hover { background-color: #8e44ad; }")
        gallery_btn.clicked.connect(self.gallery_requested.emit)
        actions_layout.addWidget(gallery_btn)

        layout.addWidget(actions)

        folder_btn = QPushButton("📂 Abrir carpeta de capturas")
        folder_btn.setFixedHeight(40)
        folder_btn.setStyleSheet(
            "QPushButton { background-color: #f8f9fa; color: #34495e;"
            " font-size: 12px; font-weight: bold; border-radius: 6px;"
            " border: 1px solid #bdc3c7; }"
            "QPushButton:hover { background-color: #e9ecef; }")
        folder_btn.clicked.connect(self._open_screenshots_folder)
        layout.addWidget(folder_btn)

        info = QGroupBox("Atajos y uso")
        info_layout = QVBoxLayout(info)
        info_text = QLabel(
            "• Presiona «Impr Pant» (PrintScreen) para capturar al instante\n"
            "• Arrastra para seleccionar el área; Esc o clic derecho cancela\n"
            "• El editor permite zoom/pan, recorte, pixelado, numeración, "
            "cuentagotas, textos, borradores, OCR y análisis IA\n"
            "• Rueda + Ctrl hace zoom · botón central o Espacio+arrastrar "
            "desplaza la imagen\n"
            "• Ctrl+S guarda · Ctrl+C copia · Ctrl+Z deshace · Ctrl+Y rehace\n"
            "• La galería muestra y abre todas tus capturas guardadas\n"
            "• La ventana se oculta a la bandeja al cerrarla\n"
            "• Las capturas se guardan en la carpeta «screenshots»")
        info_text.setWordWrap(True)
        info_text.setStyleSheet(
            "font-size: 11px; color: #34495e; padding: 6px; line-height: 150%;")
        info_layout.addWidget(info_text)
        layout.addWidget(info)

        layout.addStretch()

        exit_btn = QPushButton("✖ Salir de QuickSnap")
        exit_btn.setFixedHeight(38)
        exit_btn.setStyleSheet(
            "QPushButton { background-color: #e74c3c; color: white;"
            " font-size: 12px; font-weight: bold; border-radius: 6px; }"
            "QPushButton:hover { background-color: #c0392b; }")
        exit_btn.clicked.connect(self.quit_requested.emit)
        layout.addWidget(exit_btn)

    # ------------------------------------------------------------------
    def _update_counter(self):
        count = len(list(SCREENSHOTS_DIR.glob("quicksnap_*.png")))
        self.counter_label.setText(
            f"{count} captura{'s' if count != 1 else ''} guardada"
            f"{'s' if count != 1 else ''}")

    def _open_screenshots_folder(self):
        SCREENSHOTS_DIR.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(SCREENSHOTS_DIR)))

    # ------------------------------------------------------------------
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        self._update_counter()

    def closeEvent(self, event):  # noqa: N802
        # Hiding keeps the tray app alive; use «Salir» to really quit.
        event.ignore()
        self.hide()
