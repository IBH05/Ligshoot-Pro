"""
Toast Notifications
===================
Small, non-intrusive notifications that appear at the bottom of the parent
window and disappear automatically.  They replace ``QMessageBox`` for simple
feedback such as "saved", "copied" or "cropped".

Toasts are *child widgets* (not top-level windows).  Using a child avoids the
Windows ``UpdateLayeredWindowIndirect`` warnings that translucent top-level
windows can produce and keeps the toast inside the application window.
"""

from PyQt6.QtCore import (
    QEasingCurve, QPoint, QPropertyAnimation, Qt, QTimer, pyqtSignal,
)
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)


class ToastNotification(QWidget):
    """Auto-hiding toast notification shown inside its parent window."""

    closed = pyqtSignal()

    COLORS = {
        "success": ("#27ae60", "✅"),
        "error": ("#e74c3c", "❌"),
        "warning": ("#f39c12", "⚠️"),
        "info": ("#3498db", "ℹ️"),
    }

    def __init__(self, parent, message, toast_type="info", duration=3000):
        super().__init__(parent)
        self._duration = int(duration)
        self._bg_color, icon = self.COLORS.get(
            toast_type, self.COLORS["info"])

        # Child widget: clicks pass through, no native layered window.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

        self._init_ui(message, icon)
        self.adjustSize()
        self._position()
        self.hide()

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide_toast)

        self._slide = QPropertyAnimation(self, b"pos", self)
        self._slide.setDuration(180)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)

    # ------------------------------------------------------------------
    def _init_ui(self, message, icon):
        # Outer transparent margin gives the drop shadow room to render.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        card = QWidget(self)
        card.setObjectName("toastCard")
        card.setStyleSheet(
            "QWidget#toastCard {"
            f" background-color: {self._bg_color};"
            " border-radius: 8px; }")

        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(16, 10, 18, 10)
        card_layout.setSpacing(10)

        icon_label = QLabel(icon, card)
        icon_label.setStyleSheet(
            "font-size: 16px; background: transparent; color: white;")
        card_layout.addWidget(icon_label)

        text_label = QLabel(message, card)
        text_label.setWordWrap(True)
        text_label.setMaximumWidth(460)
        text_label.setStyleSheet(
            "font-size: 13px; color: white; font-weight: 500;"
            " background: transparent;")
        card_layout.addWidget(text_label)

        outer.addWidget(card)

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(18)
        shadow.setColor(QColor(0, 0, 0, 120))
        shadow.setOffset(0, 3)
        card.setGraphicsEffect(shadow)

    def _position(self):
        parent = self.parentWidget()
        if parent is None:
            return
        x = max(0, (parent.width() - self.width()) // 2)
        y = max(0, parent.height() - self.height() - 30)
        self._target_pos = QPoint(x, y)
        self.move(self._target_pos)

    # ------------------------------------------------------------------
    def show_toast(self):
        self._position()
        self.show()
        self.raise_()

        start = self._target_pos + QPoint(0, 24)
        self._slide.stop()
        self._slide.setStartValue(start)
        self._slide.setEndValue(self._target_pos)
        self._slide.start()
        self._timer.start(self._duration)

    def hide_toast(self):
        self._timer.stop()
        self._slide.stop()
        self.hide()
        self.closed.emit()
        self.deleteLater()

    # ------------------------------------------------------------------
    @classmethod
    def _spawn(cls, parent, message, toast_type, duration):
        toast = cls(parent, message, toast_type, duration)
        toast.show_toast()
        return toast

    @staticmethod
    def show_success(parent, message, duration=3000):
        return ToastNotification._spawn(
            parent, message, "success", duration)

    @staticmethod
    def show_error(parent, message, duration=4000):
        return ToastNotification._spawn(
            parent, message, "error", duration)

    @staticmethod
    def show_warning(parent, message, duration=3500):
        return ToastNotification._spawn(
            parent, message, "warning", duration)

    @staticmethod
    def show_info(parent, message, duration=3000):
        return ToastNotification._spawn(
            parent, message, "info", duration)
