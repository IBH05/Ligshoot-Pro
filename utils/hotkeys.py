"""
Global Hotkeys Module
System-wide shortcut (PrintScreen) using pynput.
"""

import time

try:
    from pynput import keyboard
except ImportError:  # pragma: no cover
    keyboard = None


class GlobalHotkeys:
    """Listens for global key presses and invokes a callback.

    The callback runs on pynput's listener thread; callers must marshal to
    the GUI thread (QuickSnapApp does this with a Qt signal).
    """

    def __init__(self, on_capture_callback):
        self.on_capture = on_capture_callback
        self.listener = None
        self._current_keys = set()
        self._last_trigger = 0.0
        self._debounce = 0.6

    def start(self):
        if keyboard is None:
            print("⚠️ pynput no está instalado; PrintScreen no estará activo.")
            return False
        try:
            self.listener = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
            self.listener.daemon = True
            self.listener.start()
            print("🎧 Hotkey global activada (PrintScreen)")
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"⚠️ No se pudieron activar los atajos globales: {exc}")
            self.listener = None
            return False

    def stop(self):
        if self.listener is not None:
            try:
                self.listener.stop()
            except Exception:  # noqa: BLE001
                pass
            self.listener = None

    # ------------------------------------------------------------------
    def _on_press(self, key):
        try:
            self._current_keys.add(key)
            if key == keyboard.Key.print_screen:
                now = time.monotonic()
                if now - self._last_trigger < self._debounce:
                    return
                self._last_trigger = now
                print("📸 PrintScreen detectado")
                self.on_capture()
        except Exception as exc:  # noqa: BLE001
            print(f"⚠️ Error en hotkey: {exc}")

    def _on_release(self, key):
        self._current_keys.discard(key)
