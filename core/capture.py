"""
Screen Capture Module
Fast, multi-monitor capture powered by mss.
"""

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from config import SCREENSHOTS_DIR, SCREENSHOT_PREFIX

try:
    import mss
except ImportError:  # pragma: no cover - only happens without dependencies
    mss = None


class ScreenCaptureError(RuntimeError):
    pass


class ScreenCapture:
    """Handles screen capture with optimized performance."""

    def _require_mss(self):
        if mss is None:
            raise ScreenCaptureError(
                "mss no está instalado. Ejecuta: pip install mss"
            )

    # ------------------------------------------------------------------
    # Monitors / grabbing
    # ------------------------------------------------------------------
    def get_monitors(self):
        """Return the monitor list (index 0 = virtual desktop of all screens)."""
        self._require_mss()
        with mss.mss() as sct:
            return list(sct.monitors)

    def get_virtual_screen_monitor(self):
        """Return the virtual desktop bounds covering every monitor."""
        self._require_mss()
        with mss.mss() as sct:
            return dict(sct.monitors[0])

    def capture_full_screen(self, monitor_index=0):
        """Capture the whole virtual desktop or a specific monitor."""
        self._require_mss()
        with mss.mss() as sct:
            monitors = sct.monitors
            if monitor_index >= len(monitors):
                raise ScreenCaptureError(
                    f"Monitor {monitor_index} no disponible "
                    f"(hay {len(monitors) - 1} monitores)."
                )
            return self._grab(sct, monitors[monitor_index])

    def capture_virtual_screen(self):
        """Capture every monitor as one BGR image.

        Returns:
            (image, monitor_dict) where monitor_dict has left/top/width/height
            in physical pixels.
        """
        self._require_mss()
        with mss.mss() as sct:
            monitor = dict(sct.monitors[0])
            return self._grab(sct, monitor), monitor

    def capture_region(self, x1, y1, x2, y2):
        """Capture a rectangle of the screen (physical pixel coordinates)."""
        self._require_mss()
        left, top = min(x1, x2), min(y1, y2)
        width, height = abs(x2 - x1), abs(y2 - y1)
        if width < 1 or height < 1:
            raise ScreenCaptureError("La región seleccionada está vacía.")
        with mss.mss() as sct:
            monitor = {"left": left, "top": top, "width": width, "height": height}
            return self._grab(sct, monitor)

    @staticmethod
    def crop(image, x1, y1, x2, y2):
        """Crop an array using pixel coordinates (clamped to the image)."""
        h, w = image.shape[:2]
        left, right = sorted((int(x1), int(x2)))
        top, bottom = sorted((int(y1), int(y2)))
        left, right = max(0, left), min(w, right)
        top, bottom = max(0, top), min(h, bottom)
        if right <= left or bottom <= top:
            return None
        return np.array(image[top:bottom, left:right], copy=True)

    @staticmethod
    def _grab(sct, monitor):
        shot = sct.grab(monitor)
        frame = np.asarray(shot)  # BGRA
        if frame.ndim == 3 and frame.shape[2] == 4:
            return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
        return frame

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def save_screenshot(self, img, filename=None):
        """Save an image to the screenshots folder. Returns the path."""
        if filename is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
            filename = f"{SCREENSHOT_PREFIX}_{timestamp}.png"

        filepath = Path(filename)
        if not filepath.is_absolute():
            filepath = SCREENSHOTS_DIR / filepath
        filepath.parent.mkdir(parents=True, exist_ok=True)

        ext = filepath.suffix.lower() or ".png"
        if not filepath.suffix:
            filepath = filepath.with_suffix(".png")
            ext = ".png"

        params = []
        if ext in (".jpg", ".jpeg"):
            params = [cv2.IMWRITE_JPEG_QUALITY, 95]
        ok, buffer = cv2.imencode(ext, img, params)
        if not ok:
            raise ScreenCaptureError(f"No se pudo codificar la imagen ({ext}).")
        filepath.write_bytes(buffer.tobytes())
        return str(filepath)

    def get_last_screenshot(self):
        """Return the most recent screenshot as a BGR array, or None."""
        screenshots = sorted(
            SCREENSHOTS_DIR.glob(f"{SCREENSHOT_PREFIX}_*.png"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for item in screenshots:
            data = np.fromfile(str(item), dtype=np.uint8)
            img = cv2.imdecode(data, cv2.IMREAD_COLOR)
            if img is not None:
                return img
        return None

    def get_last_screenshot_path(self):
        screenshots = sorted(
            SCREENSHOTS_DIR.glob(f"{SCREENSHOT_PREFIX}_*.png"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        return screenshots[0] if screenshots else None


capture = ScreenCapture()
