"""Preferencias persistentes en JSON (%APPDATA%/QuickSnap/settings.json)."""

import json
import logging
import os
import sys
from pathlib import Path

from config import APP_NAME, BASE_DIR, SCREENSHOT_PREFIX

log = logging.getLogger(__name__)


def data_dir():
    override = os.environ.get("QUICKSNAP_DATA_DIR")
    root = Path(override) if override else Path(
        os.environ.get("APPDATA", Path.home())) / APP_NAME
    root.mkdir(parents=True, exist_ok=True)
    return root


def default_save_dir():
    # Quien ya tiene capturas junto al código las sigue viendo en la biblioteca.
    local = BASE_DIR / "screenshots"
    if (not getattr(sys, "frozen", False)
            and any(local.glob(f"{SCREENSHOT_PREFIX}_*.png"))):
        return local
    return Path.home() / "Pictures" / APP_NAME


DEFAULTS = {
    "theme": "system",            # system | dark | light
    "hotkey": "print",            # capturar región o ventana
    "hotkey_screen": "",
    "hotkey_repeat": "",
    "after_capture": "editor",    # editor | clipboard | save
    "copy_on_capture": False,
    "save_dir": "",
    "capture_delay": 0,
    "close_to_tray": True,
    "ocr_language": "",           # vacío = idiomas del perfil de Windows
    "translate_to": "es",
    "translate_offline": False,   # no enviar el texto a Google
    "island": True,               # isla dinámica arriba en la pantalla
    "ocr_prefetch": True,         # leer la región antes de que se pida
    "ocr_engine": "precise",      # precise (RapidOCR) | fast (Windows)
    "color": "#ff3b30",
    "stroke": 4,
    "font_size": 24,
    "tool_styles": {},            # herramienta -> color, grosor y tamaño propios
    "confirm_selection": True,    # ajustar la región antes de capturar
    "close_after_copy": False,
    "last_region": [],            # [x, y, ancho, alto] en píxeles de pantalla
}


class Settings:
    def __init__(self, path=None):
        self.path = Path(path) if path else data_dir() / "settings.json"
        self._values = dict(DEFAULTS)
        self.load()

    def load(self):
        try:
            stored = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            log.warning("Ajustes ilegibles; se usan los predeterminados")
            return
        if not isinstance(stored, dict):
            return
        for key, default in DEFAULTS.items():
            if type(stored.get(key)) is type(default):
                self._values[key] = stored[key]

    def save(self):
        temp = self.path.with_suffix(".tmp")
        try:
            temp.write_text(json.dumps(self._values, indent=2), encoding="utf-8")
            os.replace(temp, self.path)
        except OSError:
            log.exception("No se pudieron guardar los ajustes")

    def get(self, key):
        return self._values[key]

    def set(self, key, value):
        if key not in DEFAULTS:
            raise KeyError(key)
        if self._values[key] != value:
            self._values[key] = value
            self.save()

    @property
    def save_dir(self):
        custom = self._values["save_dir"]
        path = Path(custom) if custom else default_save_dir()
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            log.warning("Carpeta %s no disponible", path)
            path = default_save_dir()
            path.mkdir(parents=True, exist_ok=True)
        return path
