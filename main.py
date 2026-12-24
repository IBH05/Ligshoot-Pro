"""
QuickSnap - Main Entry Point
Modern screenshot tool with a professional editor.
"""

import ctypes
import sys
from io import BytesIO

import cv2
import numpy as np

# Windows consoles are not always UTF-8; avoid crashing on emoji log lines.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass


def _enable_dpi_awareness():
    """Best-effort per-monitor DPI awareness (must run before Qt)."""
    if sys.platform != "win32":
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:  # noqa: BLE001
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


_enable_dpi_awareness()

from PyQt6.QtCore import QObject, QTimer, Qt, pyqtSignal  # noqa: E402
from PyQt6.QtGui import QIcon, QPixmap  # noqa: E402
from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from config import APP_NAME, APP_VERSION, ORGANIZATION  # noqa: E402
from core.capture import capture  # noqa: E402
from ui.app_window import AppWindow  # noqa: E402
from ui.editor_window import EditorWindow  # noqa: E402
from ui.gallery_window import GalleryWindow  # noqa: E402
from ui.overlay import CaptureOverlay  # noqa: E402
from utils.hotkeys import GlobalHotkeys  # noqa: E402
from utils.tray import SystemTray  # noqa: E402


def _build_icon():
    try:
        from utils.tray import SystemTray
        image = SystemTray._create_image()
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        pixmap = QPixmap()
        pixmap.loadFromData(buffer.getvalue(), "PNG")
        return QIcon(pixmap)
    except Exception:  # noqa: BLE001
        return QIcon()


class QuickSnapApp(QObject):
    """Application controller.

    Signals are used as thread-safe bridges: pynput and pystray callbacks run
    on their own threads and only emit signals; Qt delivers the slots on the
    GUI thread.
    """

    capture_requested = pyqtSignal()
    show_requested = pyqtSignal()
    quit_requested = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.app = QApplication(sys.argv)
        self.app.setApplicationName(APP_NAME)
        self.app.setApplicationVersion(APP_VERSION)
        self.app.setOrganizationName(ORGANIZATION)
        self.app.setQuitOnLastWindowClosed(False)
        self.app.setWindowIcon(_build_icon())

        self.app_window = None
        self.editor_windows = []
        self.gallery_window = None
        self.overlay = None
        self._restore_app_window = False
        self._quitting = False

        self.hotkeys = GlobalHotkeys(lambda: self.capture_requested.emit())
        self.tray = SystemTray(
            on_capture_callback=lambda: self.capture_requested.emit(),
            on_show_callback=lambda: self.show_requested.emit(),
            on_quit_callback=lambda: self.quit_requested.emit(),
        )

        self.capture_requested.connect(self.start_capture)
        self.show_requested.connect(self.show_app_window)
        self.quit_requested.connect(self.quit)
        self.app.aboutToQuit.connect(self._cleanup)

    # ------------------------------------------------------------------
    def run(self):
        print(f"🚀 Iniciando {APP_NAME} {APP_VERSION}...")
        self.hotkeys.start()
        self.tray.start()
        self.show_app_window()
        return self.app.exec()

    # ------------------------------------------------------------------
    def show_app_window(self):
        if self._quitting:
            return
        if self.app_window is None:
            self.app_window = AppWindow()
            self.app_window.capture_requested.connect(self.capture_requested.emit)
            self.app_window.edit_last_requested.connect(self.edit_last_screenshot)
            self.app_window.gallery_requested.connect(self.show_gallery)
            self.app_window.quit_requested.connect(self.quit_requested.emit)
        self.app_window.show()
        self.app_window.setWindowState(
            self.app_window.windowState() & ~Qt.WindowState.WindowMinimized)
        self.app_window.activateWindow()
        self.app_window.raise_()

    # ------------------------------------------------------------------
    def start_capture(self):
        if self._quitting:
            return
        if self.overlay is not None:
            print("⏳ Ya hay una captura en curso.")
            return

        self._restore_app_window = bool(
            self.app_window is not None and self.app_window.isVisible())
        if self._restore_app_window:
            self.app_window.hide()
            # Give the compositor a moment to actually hide the window.
            QTimer.singleShot(130, self._open_overlay)
        else:
            self._open_overlay()

    def _open_overlay(self):
        if self._quitting or self.overlay is not None:
            return
        try:
            print("📸 Preparando captura...")
            self.overlay = CaptureOverlay()
        except Exception as exc:  # noqa: BLE001
            self.overlay = None
            self._restore_window_after_capture()
            QMessageBox.critical(
                self.app_window, "Captura",
                f"No se pudo iniciar la captura:\n{exc}")
            return

        self.overlay.selection_made.connect(self._on_area_selected)
        self.overlay.cancelled.connect(self._on_capture_cancelled)
        self.overlay.destroyed.connect(self._on_overlay_destroyed)
        self.overlay.show()

    def _on_overlay_destroyed(self, *_args):
        self.overlay = None

    def _restore_window_after_capture(self):
        if self._restore_app_window:
            self._restore_app_window = False
            self.show_app_window()

    # ------------------------------------------------------------------
    def _on_area_selected(self, image):
        print("📐 Área seleccionada")
        try:
            path = capture.save_screenshot(image)
            print(f"💾 Captura guardada: {path}")
        except Exception as exc:  # noqa: BLE001
            path = None
            print(f"⚠️ No se pudo guardar la captura: {exc}")

        self._restore_window_after_capture()
        self.open_editor(image, saved_path=path)

        if path:
            self.tray.notify("QuickSnap", f"Captura guardada:\n{path}")

    def _on_capture_cancelled(self):
        print("❌ Captura cancelada")
        self._restore_window_after_capture()

    # ------------------------------------------------------------------
    def open_editor(self, image, saved_path=None):
        if image is None:
            return
        editor = EditorWindow(image, saved_path=saved_path)
        editor.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.editor_windows.append(editor)

        def _forget(_obj=None, window=editor):
            if window in self.editor_windows:
                self.editor_windows.remove(window)

        editor.destroyed.connect(_forget)
        editor.show()
        editor.raise_()
        editor.activateWindow()

    def edit_last_screenshot(self):
        image = capture.get_last_screenshot()
        if image is None:
            QMessageBox.warning(
                self.app_window, "QuickSnap",
                "No hay capturas previas disponibles.")
            return
        self.open_editor(image, saved_path=str(capture.get_last_screenshot_path()))

    # ------------------------------------------------------------------
    def show_gallery(self):
        """Show (or refresh) the screenshot gallery."""
        if self._quitting:
            return
        if self.gallery_window is None:
            self.gallery_window = GalleryWindow()
            self.gallery_window.open_image_requested.connect(
                self.open_image_from_gallery)
            self.gallery_window.destroyed.connect(
                self._on_gallery_destroyed)
        else:
            self.gallery_window.load_gallery()
        self.gallery_window.show()
        self.gallery_window.activateWindow()
        self.gallery_window.raise_()

    def _on_gallery_destroyed(self, *_args):
        self.gallery_window = None

    def open_image_from_gallery(self, path):
        """Open an image selected in the gallery inside the editor."""
        try:
            data = np.fromfile(path, dtype=np.uint8)
            image = cv2.imdecode(data, cv2.IMREAD_COLOR)
        except Exception:  # noqa: BLE001
            image = None
        if image is None:
            QMessageBox.warning(
                self.app_window, "QuickSnap",
                "No se pudo cargar la imagen seleccionada.")
            return
        self.open_editor(image, saved_path=path)

    # ------------------------------------------------------------------
    def quit(self):
        if self._quitting:
            return
        self._quitting = True
        print("👋 Cerrando QuickSnap...")
        self._cleanup()
        self.app.quit()

    def _cleanup(self):
        try:
            self.hotkeys.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.tray.stop()
        except Exception:  # noqa: BLE001
            pass
        for editor in list(self.editor_windows):
            try:
                editor.close()
            except Exception:  # noqa: BLE001
                pass
        if self.gallery_window is not None:
            try:
                self.gallery_window.close()
            except Exception:  # noqa: BLE001
                pass


def main():
    controller = QuickSnapApp()
    return controller.run()


if __name__ == "__main__":
    sys.exit(main())
