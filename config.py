"""
QuickSnap Configuration
Global settings and constants.
"""

from pathlib import Path

# ================= APP =================
APP_NAME = "QuickSnap"
APP_VERSION = "1.0.0"
ORGANIZATION = "QuickSnap"

# ================= PATHS =================
BASE_DIR = Path(__file__).resolve().parent
SCREENSHOTS_DIR = BASE_DIR / "screenshots"
SCREENSHOTS_DIR.mkdir(exist_ok=True)

SCREENSHOT_PREFIX = "quicksnap"
SCREENSHOT_GLOB = f"{SCREENSHOT_PREFIX}_*.png"

# ================= CAPTURE SETTINGS =================
SNAP_DISTANCE = 8
MAGNIFIER_SIZE = 140
MAGNIFIER_ZOOM = 4
OVERLAY_DIM_ALPHA = 120          # 0-255, darkness outside the selection
MIN_SELECTION_SIZE = 3           # px (screen space)

# ================= EDITOR SETTINGS =================
MAX_UNDO_STACK = 30
DEFAULT_PEN_WIDTH = 3
DEFAULT_COLOR = "#ff0000"
MIN_PEN_WIDTH = 1
MAX_PEN_WIDTH = 40

# ================= ERASER SETTINGS =================
ERASER_BRUSH_SIZE = 30
ERASER_MIN_POINTS = 5
INPAINT_RADIUS = 5

# ================= OCR SETTINGS =================
OCR_LANGUAGES = {
    "es": "Español",
    "en": "Inglés",
    "ch": "Chino",
    "japan": "Japonés",
    "korean": "Coreano",
    "fr": "Francés",
    "de": "Alemán",
    "it": "Italiano",
    "pt": "Portugués",
    "ru": "Ruso",
    "ar": "Árabe",
}
DEFAULT_OCR_LANG = "en"
OCR_CONFIDENCE_THRESHOLD = 0.5
OCR_BOX_COLOR = (0, 255, 255)
OCR_TEXT_COLOR = (255, 255, 0)

# Translation codes used by Google Translate (deep-translator).
OCR_TO_TRANSLATE_CODE = {
    "es": "es",
    "en": "en",
    "ch": "zh-CN",
    "japan": "ja",
    "korean": "ko",
    "fr": "fr",
    "de": "de",
    "it": "it",
    "pt": "pt",
    "ru": "ru",
    "ar": "ar",
}

# ================= TRANSLATION SETTINGS =================
TRANSLATION_LANGUAGES = {
    "auto": "🔍 Auto-detectar",
    "es": "🇪🇸 Español",
    "en": "🇺🇸 Inglés",
    "fr": "🇫🇷 Francés",
    "de": "🇩🇪 Alemán",
    "it": "🇮🇹 Italiano",
    "pt": "🇵🇹 Portugués",
    "ru": "🇷🇺 Ruso",
    "ja": "🇯🇵 Japonés",
    "ko": "🇰🇷 Coreano",
    "zh-CN": "🇨🇳 Chino (Simplificado)",
    "zh-TW": "🇹🇼 Chino (Tradicional)",
    "ar": "🇸🇦 Árabe",
    "hi": "🇮🇳 Hindi",
    "nl": "🇳🇱 Holandés",
    "pl": "🇵🇱 Polaco",
    "tr": "🇹🇷 Turco",
    "sv": "🇸🇪 Sueco",
    "uk": "🇺🇦 Ucraniano",
    "vi": "🇻🇳 Vietnamita",
}
DEFAULT_TRANSLATION_TARGET = "es"
TRANSLATION_MAX_CHUNK = 4500

# ================= VISION / LENS SETTINGS =================
VISION_CLASSIFICATION_MODEL = "google/vit-base-patch16-224"
VISION_DETECTION_MODEL = "facebook/detr-resnet-50"
VISION_CLASSIFICATION_THRESHOLD = 0.10
VISION_DETECTION_THRESHOLD = 0.70
VISION_MAX_CLASSIFICATIONS = 5
VISION_MAX_DETECTIONS = 10
VISION_BOX_COLORS = [
    (255, 0, 0), (0, 255, 0), (0, 0, 255),
    (255, 255, 0), (255, 0, 255), (0, 255, 255),
    (255, 128, 0), (128, 0, 255), (0, 128, 255), (255, 0, 128),
]
SEARCH_ENGINES = {
    "google": "https://www.google.com/search?q={query}",
    "google_images": "https://www.google.com/search?tbm=isch&q={query}",
    "wikipedia": "https://es.wikipedia.org/wiki/Special:Search?search={query}",
    "bing": "https://www.bing.com/search?q={query}",
}
DEFAULT_SEARCH_ENGINE = "google"

# ================= UI SETTINGS =================
WINDOW_TITLE = APP_NAME
OVERLAY_OPACITY = 0.3
SELECTION_COLOR = "#00ff00"

# ================= HOTKEYS =================
HOTKEY_CAPTURE = "print screen"
HOTKEY_SAVE = "ctrl+s"
HOTKEY_COPY = "ctrl+c"
HOTKEY_UNDO = "ctrl+z"
HOTKEY_REDO = "ctrl+y"
HOTKEY_CLOSE = "escape"

# ================= TOOLS =================
TOOLS = {
    "arrow": "➤",
    "rectangle": "▭",
    "blur": "◌",
    "highlighter": "🖍",
    "text": "T",
    "eraser_brush": "🖌",
    "eraser_lasso": "✂",
    "remove_bg": "🎭",
    "ocr": "🔍",
    "lens": "🔎",
    "crop": "✂️",
    "pixelate": "▦",
    "numbering": "🔢",
    "eyedropper": "💉",
}

# ================= ZOOM SETTINGS =================
ZOOM_MIN = 0.10          # 10 %
ZOOM_MAX = 10.0          # 1000 %
ZOOM_STEP = 1.25         # factor per zoom step
ZOOM_DEFAULT = 1.0       # 100 %
ZOOM_FIT_PADDING = 20    # pixels of padding for "fit to window"

# ================= CROP SETTINGS =================
CROP_OVERLAY_COLOR = (0, 0, 0, 128)   # dark area outside the crop
CROP_BORDER_COLOR = (255, 255, 255)   # crop border (RGB)
CROP_BORDER_WIDTH = 2
CROP_MIN_SIZE = 10                    # minimum crop size in pixels

# ================= PIXELATE SETTINGS =================
PIXELATE_BLOCK_SIZE = 12  # block size in pixels
PIXELATE_MIN_BLOCK = 4
PIXELATE_MAX_BLOCK = 50

# ================= NUMBERING SETTINGS =================
NUMBERING_RADIUS = 18
NUMBERING_FONT_SIZE = 16
NUMBERING_BG_COLOR = "#e74c3c"
NUMBERING_TEXT_COLOR = "#ffffff"
NUMBERING_BORDER_WIDTH = 2

# ================= GALLERY SETTINGS =================
GALLERY_THUMBNAIL_SIZE = (180, 120)
GALLERY_MAX_ITEMS = 50

# ================= TOOL SHORTCUTS =================
# Applied only while the canvas has focus, so text fields keep working.
TOOL_SHORTCUTS = {
    "a": "arrow",
    "r": "rectangle",
    "b": "blur",
    "h": "highlighter",
    "t": "text",
    "c": "crop",
    "p": "pixelate",
    "n": "numbering",
    "i": "eyedropper",
    "o": "ocr",
    "l": "lens",
}

# ================= TEXT TOOL SETTINGS =================
AVAILABLE_FONTS = [
    "Arial", "Segoe UI", "Calibri", "Times New Roman",
    "Courier New", "Verdana", "Tahoma", "Georgia",
    "Comic Sans MS", "Impact",
]
DEFAULT_FONT = "Arial"
DEFAULT_FONT_SIZE = 24
MIN_FONT_SIZE = 8
MAX_FONT_SIZE = 120
TEXT_STYLES = {
    "normal": "A",
    "bold": "B",
    "italic": "I",
    "underline": "U",
}
