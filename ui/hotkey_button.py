"""Botón que graba una combinación de teclas para un atajo global."""

from PyQt6.QtCore import QEvent, Qt, pyqtSignal
from PyQt6.QtWidgets import QPushButton

from config import MOD_ALT, MOD_CONTROL, MOD_SHIFT, VK_SNAPSHOT
from core import hotkeys

_MODIFIER_KEYS = (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt,
                  Qt.Key.Key_Meta, Qt.Key.Key_AltGr)


class HotkeyButton(QPushButton):
    _recording = False      # Qt llama a event() antes de terminar __init__
    recorded = pyqtSignal(str)      # "" = quitar el atajo
    recording = pyqtSignal(bool)    # para soltar los atajos mientras se graba

    def __init__(self, value):
        super().__init__()
        self.setMinimumWidth(320)
        self.setToolTip("Clic y pulsa la combinación · Supr la quita · Esc cancela")
        self.set_value(value)
        self.clicked.connect(lambda _=False: self.start())

    def set_value(self, value):
        self.value = value
        self.setText(hotkeys.label(value))

    def start(self):
        if self._recording:
            return
        self._recording = True
        self.setText("Pulsa la combinación…")
        self.recording.emit(True)
        self.grabKeyboard()

    def stop(self):
        if not self._recording:
            return
        self._recording = False
        self.releaseKeyboard()
        self.set_value(self.value)
        self.recording.emit(False)

    def _finish(self, value):
        self.stop()
        self.recorded.emit(value)

    def _capture(self, event, key):
        flags = event.modifiers()
        modifiers = sum(flag for qt, flag in (
            (Qt.KeyboardModifier.ControlModifier, MOD_CONTROL),
            (Qt.KeyboardModifier.AltModifier, MOD_ALT),
            (Qt.KeyboardModifier.ShiftModifier, MOD_SHIFT)) if flags & qt)
        if hotkeys.allowed(modifiers, key):
            self._finish(hotkeys.encode(modifiers, key))
        else:
            self.setText("Usa Ctrl o Alt, Impr Pant o F1-F24")

    def event(self, event):
        if self._recording and event.type() == QEvent.Type.ShortcutOverride:
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event):  # noqa: N802
        if not self._recording:
            super().keyPressEvent(event)
            return
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.stop()
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._finish("")
        elif key not in _MODIFIER_KEYS and key != Qt.Key.Key_Print:
            self._capture(event, event.nativeVirtualKey())

    def keyReleaseEvent(self, event):  # noqa: N802
        # Windows solo entrega Impr Pant al soltar la tecla.
        if self._recording and event.key() == Qt.Key.Key_Print:
            self._capture(event, VK_SNAPSHOT)
        else:
            super().keyReleaseEvent(event)

    def focusOutEvent(self, event):  # noqa: N802
        self.stop()
        super().focusOutEvent(event)
