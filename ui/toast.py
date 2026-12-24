"""Aviso breve no intrusivo dentro de la ventana."""

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QLabel

from ui.theme import theme


def toast(parent, message, error=False, duration=2600):
    previous = getattr(parent, "_toast", None)
    if previous is not None:
        previous.hide()
        previous.deleteLater()
    label = QLabel(message, parent)
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    label.setWordWrap(True)
    accent = theme.color("danger" if error else "accent").name()
    label.setStyleSheet(
        f"background: {theme.color('raised').name()}; color: {theme.color('text').name()};"
        f" border: 1px solid {accent}; border-radius: 9px; padding: 10px 16px;")
    width = min(label.fontMetrics().horizontalAdvance(message) + 56,
                parent.width() - 40)
    label.setFixedWidth(max(180, width))
    label.adjustSize()
    label.move((parent.width() - label.width()) // 2,
               parent.height() - label.height() - 46)
    label.show()
    label.raise_()
    parent._toast = label

    def dismiss():
        if getattr(parent, "_toast", None) is label:
            parent._toast = None
            label.deleteLater()

    # El temporizador es hijo del aviso: muere con él si se sustituye antes.
    timer = QTimer(label)
    timer.setSingleShot(True)
    timer.timeout.connect(dismiss)
    timer.start(5000 if error else duration)
