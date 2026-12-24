"""
Loading Overlay
===============
Non-blocking overlay with an animated spinner, status message, optional
progress bar, elapsed time and optional cancel button.  Used for OCR,
translation, background removal and vision analysis.
"""

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import (
    QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)


class SpinnerWidget(QWidget):
    """Small circular spinner drawn with QPainter (no external assets)."""

    def __init__(self, size=60, parent=None):
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._angle = 0
        self._color = QColor("#3498db")
        self._trail_color = QColor(52, 152, 219, 45)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(30)

    def _advance(self):
        self._angle = (self._angle + 6) % 360
        self.update()

    def set_color(self, color):
        self._color = QColor(color)
        self._trail_color = QColor(color)
        self._trail_color.setAlpha(45)

    def start(self):
        if not self._timer.isActive():
            self._timer.start(30)

    def stop(self):
        self._timer.stop()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx = self.width() / 2
        cy = self.height() / 2
        radius = min(self.width(), self.height()) / 2 - 5

        painter.setPen(QPen(self._trail_color, 4,
                            Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawEllipse(
            int(cx - radius), int(cy - radius),
            int(radius * 2), int(radius * 2))

        painter.setPen(QPen(self._color, 4,
                            Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap))
        painter.drawArc(
            int(cx - radius), int(cy - radius),
            int(radius * 2), int(radius * 2),
            int(self._angle * 16), int(270 * 16))
        painter.end()


class LoadingOverlay(QWidget):
    """Semi-transparent overlay that covers its parent window."""

    cancel_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(
            Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self._cancellable = False
        self._elapsed_seconds = 0
        self._init_ui()
        self.hide()

    # ------------------------------------------------------------------
    def _init_ui(self):
        outer = QVBoxLayout(self)
        outer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.setSpacing(15)

        card = QWidget()
        card.setObjectName("loadingCard")
        card.setFixedWidth(360)
        card.setStyleSheet("""
            QWidget#loadingCard {
                background-color: rgba(44, 62, 80, 235);
                border-radius: 12px;
                border: 1px solid rgba(255, 255, 255, 35);
            }
        """)

        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(30, 26, 30, 26)
        card_layout.setSpacing(12)
        card_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.spinner = SpinnerWidget(size=60)
        self.spinner.set_color("#3498db")
        card_layout.addWidget(
            self.spinner, alignment=Qt.AlignmentFlag.AlignCenter)

        self.title_label = QLabel("Procesando...")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setStyleSheet(
            "font-size: 16px; font-weight: bold; color: #ecf0f1;"
            " background: transparent;")
        card_layout.addWidget(self.title_label)

        self.status_label = QLabel("Por favor espera...")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet(
            "font-size: 12px; color: #bdc3c7; background: transparent;")
        card_layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: rgba(255, 255, 255, 35);
                border-radius: 4px;
                border: none;
            }
            QProgressBar::chunk {
                background-color: #3498db;
                border-radius: 4px;
            }
        """)
        self.progress_bar.hide()
        card_layout.addWidget(self.progress_bar)

        self.time_label = QLabel("")
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.time_label.setStyleSheet(
            "font-size: 10px; color: #95a5a6; background: transparent;")
        card_layout.addWidget(self.time_label)

        self.cancel_btn = QPushButton("✖ Cancelar")
        self.cancel_btn.setFixedHeight(34)
        self.cancel_btn.setStyleSheet("""
            QPushButton {
                background-color: rgba(231, 76, 60, 210);
                color: white; font-size: 12px; font-weight: bold;
                border-radius: 6px; border: none; padding: 0 20px;
            }
            QPushButton:hover { background-color: #c0392b; }
        """)
        self.cancel_btn.clicked.connect(self._on_cancel)
        self.cancel_btn.hide()
        card_layout.addWidget(
            self.cancel_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        outer.addWidget(card, alignment=Qt.AlignmentFlag.AlignCenter)

        self._time_timer = QTimer(self)
        self._time_timer.timeout.connect(self._tick)

    # ------------------------------------------------------------------
    def show_loading(self, title="Procesando...", message="Por favor espera...",
                     cancellable=False, show_progress=False):
        self.title_label.setText(title)
        self.status_label.setText(message)
        self._cancellable = bool(cancellable)
        self.cancel_btn.setVisible(self._cancellable)
        self.progress_bar.setVisible(bool(show_progress))
        self.progress_bar.setValue(0)
        self._elapsed_seconds = 0
        self.time_label.setText("")
        self._time_timer.start(1000)
        if self.parent():
            self.setGeometry(self.parent().rect())
        self.spinner.start()
        self.show()
        self.raise_()

    def update_message(self, message):
        self.status_label.setText(message)

    def update_title(self, title):
        self.title_label.setText(title)

    def set_progress(self, value):
        self.progress_bar.setVisible(True)
        self.progress_bar.setValue(max(0, min(100, int(value))))

    def set_cancellable(self, cancellable):
        self._cancellable = bool(cancellable)
        self.cancel_btn.setVisible(self._cancellable)

    def hide_loading(self):
        self._time_timer.stop()
        self.spinner.stop()
        self.hide()

    def is_loading(self):
        return self.isVisible()

    def _on_cancel(self):
        self.cancel_requested.emit()
        self.hide_loading()

    def _tick(self):
        self._elapsed_seconds += 1
        minutes, seconds = divmod(self._elapsed_seconds, 60)
        if minutes:
            self.time_label.setText(f"⏱ {minutes}m {seconds}s")
        else:
            self.time_label.setText(f"⏱ {seconds}s")

    # ------------------------------------------------------------------
    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(0, 0, 0, 180))
        painter.end()

    def resizeEvent(self, event):  # noqa: N802
        if self.parent():
            self.setGeometry(self.parent().rect())
        super().resizeEvent(event)
