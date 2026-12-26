"""Constantes de la aplicación. Las preferencias del usuario viven en core/settings.py."""

from pathlib import Path

APP_NAME = "QuickSnap"
APP_VERSION = "2.8.0"
ORGANIZATION = "QuickSnap"

BASE_DIR = Path(__file__).resolve().parent
SCREENSHOT_PREFIX = "quicksnap"
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")

# Modificadores y teclas de Win32 para los atajos globales
MOD_ALT, MOD_CONTROL, MOD_SHIFT = 0x0001, 0x0002, 0x0004
VK_SNAPSHOT = 0x2C
# Valores guardados por la 2.0, anteriores a los atajos personalizables.
LEGACY_HOTKEYS = {
    "print": f"0:{VK_SNAPSHOT}",
    "ctrl_print": f"{MOD_CONTROL}:{VK_SNAPSHOT}",
    "ctrl_shift_s": f"{MOD_CONTROL | MOD_SHIFT}:{ord('S')}",
    "ctrl_shift_x": f"{MOD_CONTROL | MOD_SHIFT}:{ord('X')}",
    "ctrl_alt_a": f"{MOD_CONTROL | MOD_ALT}:{ord('A')}",
}

ZOOM_MIN = 0.05
ZOOM_MAX = 16.0
ZOOM_STEP = 1.2
MAX_UNDO = 60
MIN_CROP = 8

PALETTE = ["#ff3b30", "#ff9500", "#ffcc00", "#34c759",
           "#0a84ff", "#bf5af2", "#ffffff", "#111111"]

TRANSLATION_LANGUAGES = {
    "es": "Español", "en": "Inglés", "fr": "Francés", "de": "Alemán",
    "it": "Italiano", "pt": "Portugués", "ru": "Ruso", "ja": "Japonés",
    "ko": "Coreano", "zh-CN": "Chino (simplificado)",
    "zh-TW": "Chino (tradicional)", "ar": "Árabe", "hi": "Hindi",
    "nl": "Neerlandés", "pl": "Polaco", "tr": "Turco", "sv": "Sueco",
    "uk": "Ucraniano", "vi": "Vietnamita",
}
TRANSLATION_MAX_CHUNK = 4500

VISION_CLASSIFICATION_MODEL = "google/vit-base-patch16-224"
VISION_DETECTION_MODEL = "facebook/detr-resnet-50"
VISION_CLASSIFICATION_THRESHOLD = 0.10
VISION_DETECTION_THRESHOLD = 0.70
SEARCH_URL = "https://www.google.com/search?q={query}"
