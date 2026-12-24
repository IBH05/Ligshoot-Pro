"""
System Tray Module
Background tray icon with quick actions (pystray).
"""

import threading

from PIL import Image, ImageDraw

try:
    import pystray
    from pystray import MenuItem as item
except ImportError:  # pragma: no cover
    pystray = None
    item = None


class SystemTray:
    """Manages the system tray icon.

    Callbacks run on pystray's thread; callers must marshal to the GUI thread.
    """

    def __init__(self, on_capture_callback, on_show_callback, on_quit_callback):
        self.on_capture = on_capture_callback
        self.on_show = on_show_callback
        self.on_quit = on_quit_callback
        self.icon = None
        self._thread = None

    # ------------------------------------------------------------------
    @staticmethod
    def _create_image():
        img = Image.new("RGBA", (64, 64), color=(0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.rounded_rectangle([4, 4, 60, 60], radius=14, fill=(44, 62, 80))
        draw.rectangle([16, 24, 48, 48], fill=(255, 255, 255))
        draw.ellipse([24, 28, 40, 44], fill=(44, 62, 80))
        draw.rectangle([20, 17, 28, 24], fill=(255, 255, 255))
        return img

    def start(self):
        if pystray is None:
            print("⚠️ pystray no está instalado; no habrá icono de bandeja.")
            return False
        try:
            menu = (
                item("📸 Capturar", self._on_capture, default=True),
                item("🖼 Mostrar ventana", self._on_show),
                item("✖ Salir", self._on_quit),
            )
            self.icon = pystray.Icon(
                "QuickSnap", self._create_image(), "QuickSnap", menu)
            self._thread = threading.Thread(
                target=self.icon.run, name="QuickSnapTray", daemon=True)
            self._thread.start()
            print("📍 Icono de bandeja activado")
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"⚠️ No se pudo crear el icono de bandeja: {exc}")
            self.icon = None
            return False

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:  # noqa: BLE001
                pass
            self.icon = None

    # ------------------------------------------------------------------
    def _on_capture(self, icon=None, menu_item=None):
        self.on_capture()

    def _on_show(self, icon=None, menu_item=None):
        self.on_show()

    def _on_quit(self, icon=None, menu_item=None):
        self.on_quit()

    def notify(self, title, message):
        try:
            if self.icon is not None:
                self.icon.notify(message, title)
        except Exception as exc:  # noqa: BLE001
            print(f"Notificación no soportada: {exc}")
