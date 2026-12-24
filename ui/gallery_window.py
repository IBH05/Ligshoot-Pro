"""
Gallery Window
==============
Visual history of saved screenshots with thumbnails and quick actions.
"""

import os

from PyQt6.QtCore import Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QPixmap
from PyQt6.QtWidgets import (
    QGridLayout, QHBoxLayout, QLabel, QMainWindow, QMenu, QMessageBox,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from config import GALLERY_MAX_ITEMS, GALLERY_THUMBNAIL_SIZE, SCREENSHOTS_DIR


class ThumbnailWidget(QWidget):
    """Single thumbnail item in the gallery."""

    clicked = pyqtSignal(str)
    delete_requested = pyqtSignal(str)

    def __init__(self, image_path, parent=None):
        super().__init__(parent)
        self.image_path = image_path
        width, height = GALLERY_THUMBNAIL_SIZE
        self.setFixedSize(width + 20, height + 52)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(4)

        self.thumb_label = QLabel()
        self.thumb_label.setFixedSize(*GALLERY_THUMBNAIL_SIZE)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb_label.setStyleSheet(
            "background-color: #2c3e50; border-radius: 5px;")

        pixmap = QPixmap(self.image_path)
        if pixmap.isNull():
            self.thumb_label.setText("⚠️ Error")
        else:
            self.thumb_label.setPixmap(pixmap.scaled(
                *GALLERY_THUMBNAIL_SIZE,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        layout.addWidget(self.thumb_label)

        name_label = QLabel(os.path.basename(self.image_path))
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_label.setStyleSheet("font-size: 9px; color: #7f8c8d;")
        name_label.setFixedHeight(15)
        name_label.setToolTip(self.image_path)
        layout.addWidget(name_label)

        try:
            size_mb = os.path.getsize(self.image_path) / (1024 * 1024)
            size_text = f"{size_mb:.2f} MB"
        except OSError:
            size_text = ""
        size_label = QLabel(size_text)
        size_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        size_label.setStyleSheet("font-size: 9px; color: #95a5a6;")
        size_label.setFixedHeight(15)
        layout.addWidget(size_label)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.image_path)

    def contextMenuEvent(self, event):  # noqa: N802
        menu = QMenu(self)
        open_action = menu.addAction("📂 Abrir en editor")
        open_action.triggered.connect(lambda: self.clicked.emit(self.image_path))
        folder_action = menu.addAction("📁 Abrir carpeta")
        folder_action.triggered.connect(self._open_folder)
        menu.addSeparator()
        delete_action = menu.addAction("🗑 Eliminar")
        delete_action.triggered.connect(
            lambda: self.delete_requested.emit(self.image_path))
        menu.exec(event.globalPos())

    def _open_folder(self):
        QDesktopServices.openUrl(
            QUrl.fromLocalFile(os.path.dirname(self.image_path)))


class GalleryWindow(QMainWindow):
    """Gallery window showing screenshot history."""

    open_image_requested = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setWindowTitle("QuickSnap - Galería de capturas")
        self.resize(820, 620)
        self._columns = 0
        self._init_ui()
        self.load_gallery()

    # ------------------------------------------------------------------
    def _init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(10)

        header = QWidget()
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)
        title = QLabel("🖼️ Galería de capturas")
        title.setStyleSheet(
            "font-size: 20px; font-weight: bold; color: #2c3e50;")
        header_layout.addWidget(title)

        actions = QWidget()
        actions_layout = QHBoxLayout(actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(8)

        self.stats_label = QLabel("0 capturas")
        self.stats_label.setStyleSheet("font-size: 12px; color: #7f8c8d;")
        actions_layout.addWidget(self.stats_label)
        actions_layout.addStretch()

        open_folder_btn = QPushButton("📁 Abrir carpeta")
        open_folder_btn.setFixedHeight(34)
        open_folder_btn.setStyleSheet(
            "QPushButton { background-color: #3498db; color: white;"
            " font-size: 12px; font-weight: bold; border-radius: 5px;"
            " padding: 0 15px; }"
            "QPushButton:hover { background-color: #2980b9; }")
        open_folder_btn.clicked.connect(self._open_screenshots_folder)
        actions_layout.addWidget(open_folder_btn)

        refresh_btn = QPushButton("🔄 Actualizar")
        refresh_btn.setFixedHeight(34)
        refresh_btn.setStyleSheet(
            "QPushButton { background-color: #27ae60; color: white;"
            " font-size: 12px; font-weight: bold; border-radius: 5px;"
            " padding: 0 15px; }"
            "QPushButton:hover { background-color: #229954; }")
        refresh_btn.clicked.connect(self.load_gallery)
        actions_layout.addWidget(refresh_btn)

        header_layout.addWidget(actions)
        main_layout.addWidget(header)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet(
            "QScrollArea { border: none; background-color: #ecf0f1;"
            " border-radius: 5px; }")

        self.gallery_widget = QWidget()
        self.gallery_layout = QGridLayout(self.gallery_widget)
        self.gallery_layout.setSpacing(10)
        self.gallery_layout.setContentsMargins(10, 10, 10, 10)
        self.scroll_area.setWidget(self.gallery_widget)
        main_layout.addWidget(self.scroll_area, stretch=1)

        self.empty_label = QLabel(
            "No hay capturas todavía.\n\n"
            "Presiona «Impr Pant» para hacer tu primera captura.")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setStyleSheet(
            "font-size: 14px; color: #95a5a6; padding: 50px;")
        self.empty_label.hide()
        main_layout.addWidget(self.empty_label)

    # ------------------------------------------------------------------
    def _screenshot_paths(self):
        files = []
        for pattern in ("*.png", "*.jpg", "*.jpeg"):
            files.extend(SCREENSHOTS_DIR.glob(pattern))
        files = [path for path in files if path.name != ".gitkeep"]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        return files[:GALLERY_MAX_ITEMS]

    def load_gallery(self):
        while self.gallery_layout.count():
            item = self.gallery_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        screenshots = self._screenshot_paths()
        if not screenshots:
            self.empty_label.show()
            self.scroll_area.hide()
            self.stats_label.setText("0 capturas")
            return

        self.empty_label.hide()
        self.scroll_area.show()
        self.stats_label.setText(f"{len(screenshots)} capturas")

        width, _ = GALLERY_THUMBNAIL_SIZE
        columns = max(2, (self.width() - 60) // (width + 30))
        self._columns = columns
        for index, path in enumerate(screenshots):
            thumb = ThumbnailWidget(str(path))
            thumb.clicked.connect(self._on_thumbnail_clicked)
            thumb.delete_requested.connect(self._on_delete_requested)
            self.gallery_layout.addWidget(
                thumb, index // columns, index % columns)

    def _on_thumbnail_clicked(self, path):
        self.open_image_requested.emit(path)
        self.close()

    def _on_delete_requested(self, path):
        reply = QMessageBox.question(
            self, "Eliminar captura",
            f"¿Eliminar {os.path.basename(path)}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if reply == QMessageBox.StandardButton.Yes:
            try:
                os.remove(path)
                self.load_gallery()
            except OSError as exc:
                QMessageBox.warning(
                    self, "Error", f"No se pudo eliminar: {exc}")

    def _open_screenshots_folder(self):
        SCREENSHOTS_DIR.mkdir(exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(SCREENSHOTS_DIR)))

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        width, _ = GALLERY_THUMBNAIL_SIZE
        columns = max(2, (self.width() - 60) // (width + 30))
        if columns != self._columns and self.gallery_layout.count():
            self.load_gallery()
