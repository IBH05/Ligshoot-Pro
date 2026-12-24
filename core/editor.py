"""
Image Editor Module
Drawing tools, text, blur, inpainting erasers and background removal.
"""

import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import (
    DEFAULT_COLOR,
    DEFAULT_PEN_WIDTH,
    DEFAULT_FONT,
    DEFAULT_FONT_SIZE,
    ERASER_BRUSH_SIZE,
    INPAINT_RADIUS,
    NUMBERING_BG_COLOR,
    NUMBERING_BORDER_WIDTH,
    NUMBERING_FONT_SIZE,
    NUMBERING_RADIUS,
    NUMBERING_TEXT_COLOR,
    PIXELATE_BLOCK_SIZE,
)


class EditorError(RuntimeError):
    pass


# Windows font variants used to honour bold/italic instead of ignoring them.
_FONT_VARIANTS = {
    "arial": {
        "regular": "arial.ttf", "bold": "arialbd.ttf",
        "italic": "ariali.ttf", "bolditalic": "arialbi.ttf",
    },
    "segoeui": {
        "regular": "segoeui.ttf", "bold": "segoeuib.ttf",
        "italic": "segoeuii.ttf", "bolditalic": "segoeuiz.ttf",
    },
    "calibri": {
        "regular": "calibri.ttf", "bold": "calibrib.ttf",
        "italic": "calibrii.ttf", "bolditalic": "calibriz.ttf",
    },
    "timesnewroman": {
        "regular": "times.ttf", "bold": "timesbd.ttf",
        "italic": "timesi.ttf", "bolditalic": "timesbi.ttf",
    },
    "couriernew": {
        "regular": "cour.ttf", "bold": "courbd.ttf",
        "italic": "couri.ttf", "bolditalic": "courbi.ttf",
    },
    "verdana": {
        "regular": "verdana.ttf", "bold": "verdanab.ttf",
        "italic": "verdanai.ttf", "bolditalic": "verdanaz.ttf",
    },
    "tahoma": {
        "regular": "tahoma.ttf", "bold": "tahomabd.ttf",
        "italic": "tahoma.ttf", "bolditalic": "tahomabd.ttf",
    },
    "georgia": {
        "regular": "georgia.ttf", "bold": "georgiab.ttf",
        "italic": "georgiai.ttf", "bolditalic": "georgiaz.ttf",
    },
    "comicsansms": {
        "regular": "comic.ttf", "bold": "comicbd.ttf",
        "italic": "comici.ttf", "bolditalic": "comicz.ttf",
    },
    "impact": {
        "regular": "impact.ttf", "bold": "impact.ttf",
        "italic": "impact.ttf", "bolditalic": "impact.ttf",
    },
}


class ImageEditor:
    """Handles image editing operations on BGR numpy arrays."""

    def __init__(self, image):
        if image is None:
            raise EditorError("La imagen de entrada es nula.")
        self.original_image = np.array(image, copy=True)
        self.current_image = np.array(image, copy=True)
        self.color = DEFAULT_COLOR
        self.pen_width = DEFAULT_PEN_WIDTH
        self.font_family = DEFAULT_FONT
        self.font_size = DEFAULT_FONT_SIZE
        self.font_bold = False
        self.font_italic = False
        self.font_underline = False
        self.eraser_brush_size = ERASER_BRUSH_SIZE
        self.numbering_counter = 1
        self.pixelate_block_size = PIXELATE_BLOCK_SIZE

    # ------------------------------------------------------------------
    # Colors
    # ------------------------------------------------------------------
    @staticmethod
    def hex_to_bgr(hex_color):
        hex_color = hex_color.lstrip("#")
        if len(hex_color) == 3:
            hex_color = "".join(ch * 2 for ch in hex_color)
        r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
        return (b, g, r)

    @staticmethod
    def hex_to_rgb(hex_color):
        hex_color = hex_color.lstrip("#")
        if len(hex_color) == 3:
            hex_color = "".join(ch * 2 for ch in hex_color)
        return tuple(int(hex_color[i:i + 2], 16) for i in (0, 2, 4))

    # ------------------------------------------------------------------
    # Fonts
    # ------------------------------------------------------------------
    def _font_path(self):
        family = (self.font_family or DEFAULT_FONT).replace(" ", "").lower()
        variant = "regular"
        if self.font_bold and self.font_italic:
            variant = "bolditalic"
        elif self.font_bold:
            variant = "bold"
        elif self.font_italic:
            variant = "italic"

        filename = _FONT_VARIANTS.get(family, {}).get(variant)
        if filename:
            fonts_dir = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
            candidate = fonts_dir / filename
            if candidate.exists():
                return str(candidate)
            # Pillow can resolve bare Windows font names too.
            return filename

        # Unknown family: let Pillow search by name, then fall back to Arial.
        return self.font_family or "arial.ttf"

    def _get_pil_font(self):
        size = max(1, int(self.font_size))
        candidates = [self._font_path()]
        if self.font_bold:
            candidates.extend(["arialbd.ttf", "arial.ttf"])
        candidates.append("arial.ttf")
        for name in candidates:
            try:
                return ImageFont.truetype(name, size)
            except (OSError, IOError):
                continue
        return ImageFont.load_default()

    def _bgr_to_pil_image(self, cv_img):
        rgb_img = cv2.cvtColor(cv_img, cv2.COLOR_BGR2RGB)
        return Image.fromarray(rgb_img)

    def _pil_to_bgr(self, pil_img):
        rgb_array = np.asarray(pil_img)
        return cv2.cvtColor(rgb_array, cv2.COLOR_RGB2BGR)

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------
    def draw_arrow(self, img, start, end):
        color_bgr = self.hex_to_bgr(self.color)
        start = (int(start[0]), int(start[1]))
        end = (int(end[0]), int(end[1]))
        cv2.line(img, start, end, color_bgr, self.pen_width, cv2.LINE_AA)

        angle = np.arctan2(end[1] - start[1], end[0] - start[0])
        length = max(10, self.pen_width * 5)
        spread = np.pi / 6
        p1 = (int(end[0] - length * np.cos(angle - spread)),
              int(end[1] - length * np.sin(angle - spread)))
        p2 = (int(end[0] - length * np.cos(angle + spread)),
              int(end[1] - length * np.sin(angle + spread)))
        cv2.fillPoly(img, [np.array([end, p1, p2], dtype=np.int32)],
                     color_bgr, cv2.LINE_AA)
        return img

    def draw_rectangle(self, img, start, end):
        color_bgr = self.hex_to_bgr(self.color)
        cv2.rectangle(img, (int(start[0]), int(start[1])),
                      (int(end[0]), int(end[1])), color_bgr,
                      self.pen_width, cv2.LINE_AA)
        return img

    def apply_blur(self, img, start, end):
        h, w = img.shape[:2]
        x1, x2 = sorted((int(start[0]), int(end[0])))
        y1, y2 = sorted((int(start[1]), int(end[1])))
        x1, x2 = max(0, x1), min(w, x2)
        y1, y2 = max(0, y1), min(h, y2)
        if x2 - x1 < 2 or y2 - y1 < 2:
            return img
        region = img[y1:y2, x1:x2]
        ksize = min(23, max(3, min(region.shape[0], region.shape[1]) // 2))
        if ksize % 2 == 0:
            ksize -= 1
        if ksize < 3:
            return img
        img[y1:y2, x1:x2] = cv2.GaussianBlur(region, (ksize, ksize), 0)
        return img

    def draw_highlighter(self, img, start, end):
        color_bgr = self.hex_to_bgr(self.color)
        overlay = img.copy()
        cv2.line(overlay, (int(start[0]), int(start[1])),
                 (int(end[0]), int(end[1])), color_bgr,
                 max(3, self.pen_width * 3), cv2.LINE_AA)
        alpha = 0.4
        cv2.addWeighted(overlay, alpha, img, 1 - alpha, 0, img)
        return img

    def add_text(self, img, position, text):
        if not text or not text.strip():
            return img

        pil_img = self._bgr_to_pil_image(img)
        draw = ImageDraw.Draw(pil_img)
        font = self._get_pil_font()
        color_rgb = self.hex_to_rgb(self.color)
        x, y = int(position[0]), int(position[1])

        name_font = getattr(font, "path", None) is not None
        ascent, descent = font.getmetrics() if name_font else (self.font_size, 0)
        line_height = ascent + descent
        line_spacing = max(2, int(self.font_size * 0.25))
        underline_width = max(1, self.font_size // 18)

        for line in text.split("\n"):
            if line:
                draw.text((x, y), line, font=font, fill=color_rgb)
                if self.font_underline:
                    width = draw.textlength(line, font=font)
                    uy = y + ascent + max(1, descent // 2)
                    draw.line([(x, uy), (x + width, uy)],
                              fill=color_rgb, width=underline_width)
            y += line_height + line_spacing

        return self._pil_to_bgr(pil_img)

    def get_text_size(self, text):
        if not text:
            return (0, 0)
        font = self._get_pil_font()
        temp = Image.new("RGB", (1, 1))
        draw = ImageDraw.Draw(temp)
        is_ttf = getattr(font, "path", None) is not None
        ascent, descent = font.getmetrics() if is_ttf else (self.font_size, 0)
        line_height = ascent + descent
        line_spacing = max(2, int(self.font_size * 0.25))
        lines = text.split("\n")
        max_width = 0
        for line in lines:
            if line:
                max_width = max(max_width, int(draw.textlength(line, font=font)))
        total_height = line_height * len(lines) + line_spacing * max(0, len(lines) - 1)
        return (max_width, total_height)

    # ------------------------------------------------------------------
    # Smart eraser (content-aware fill)
    # ------------------------------------------------------------------
    def erase_with_brush(self, img, points):
        if img.ndim != 3 or img.shape[2] != 3:
            raise EditorError("El borrador requiere una imagen BGR de 3 canales.")
        if len(points) < 2:
            return img
        mask = np.zeros(img.shape[:2], dtype=np.uint8)
        brush = max(1, int(self.eraser_brush_size))
        pts = [(int(p[0]), int(p[1])) for p in points]
        for i in range(len(pts) - 1):
            cv2.line(mask, pts[i], pts[i + 1], 255, brush, cv2.LINE_AA)
        return cv2.inpaint(img, mask, INPAINT_RADIUS, cv2.INPAINT_TELEA)

    def erase_with_lasso(self, img, points):
        if img.ndim != 3 or img.shape[2] != 3:
            raise EditorError("El borrador requiere una imagen BGR de 3 canales.")
        if len(points) < 3:
            return img
        mask = np.zeros(img.shape[:2], dtype=np.uint8)
        polygon = np.array([(int(p[0]), int(p[1])) for p in points], dtype=np.int32)
        cv2.fillPoly(mask, [polygon], 255)
        return cv2.inpaint(img, mask, INPAINT_RADIUS, cv2.INPAINT_TELEA)

    # ------------------------------------------------------------------
    # Background removal
    # ------------------------------------------------------------------
    def remove_background(self, img):
        """Return an RGBA image with the background removed.

        Raises:
            EditorError: if rembg is not installed or processing fails.
        """
        try:
            from rembg import remove
        except ImportError as exc:
            raise EditorError(
                "rembg no está instalado. Ejecuta: pip install rembg onnxruntime"
            ) from exc

        try:
            rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
            result = remove(rgb)
            if isinstance(result, Image.Image):
                result = np.asarray(result)
            result = np.asarray(result)
            if result.ndim == 2:
                result = cv2.cvtColor(result, cv2.COLOR_GRAY2RGBA)
            elif result.shape[2] == 3:
                result = cv2.cvtColor(result, cv2.COLOR_RGB2RGBA)
            return result
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI
            raise EditorError(f"Error al eliminar el fondo: {exc}") from exc

    def composite_on_background(self, rgba_img, bg_color=(255, 255, 255)):
        """Flatten an RGBA array (RGB order) over a solid background -> BGR."""
        if rgba_img.ndim != 3 or rgba_img.shape[2] != 4:
            return rgba_img
        alpha = (rgba_img[:, :, 3:4].astype(np.float32) / 255.0)
        rgb = rgba_img[:, :, :3].astype(np.float32)
        bg = np.array(bg_color, dtype=np.float32).reshape(1, 1, 3)
        result = (rgb * alpha + bg * (1.0 - alpha)).astype(np.uint8)
        return cv2.cvtColor(result, cv2.COLOR_RGB2BGR)

    # ------------------------------------------------------------------
    # Pixelation (alternative to blur for censorship)
    # ------------------------------------------------------------------
    def apply_pixelate(self, img, start, end, block_size=None):
        """Pixelate a rectangular region by shrinking and upscaling it."""
        if block_size is None:
            block_size = self.pixelate_block_size
        block_size = max(2, int(block_size))

        h, w = img.shape[:2]
        x1, x2 = sorted((int(start[0]), int(end[0])))
        y1, y2 = sorted((int(start[1]), int(end[1])))
        x1, x2 = max(0, x1), min(w, x2)
        y1, y2 = max(0, y1), min(h, y2)
        if x2 - x1 < 2 or y2 - y1 < 2:
            return img

        region = img[y1:y2, x1:x2]
        region_h, region_w = region.shape[:2]
        small_w = max(1, region_w // block_size)
        small_h = max(1, region_h // block_size)
        small = cv2.resize(region, (small_w, small_h),
                           interpolation=cv2.INTER_LINEAR)
        pixelated = cv2.resize(small, (region_w, region_h),
                               interpolation=cv2.INTER_NEAREST)
        img[y1:y2, x1:x2] = pixelated
        return img

    # ------------------------------------------------------------------
    # Step numbering (tutorials)
    # ------------------------------------------------------------------
    def add_number_marker(self, img, position, number=None):
        """Draw a filled circle with a centered number at ``position``."""
        if number is None:
            number = self.numbering_counter
            self.numbering_counter += 1

        x, y = int(position[0]), int(position[1])
        radius = int(NUMBERING_RADIUS)
        bg_color = self.hex_to_bgr(NUMBERING_BG_COLOR)
        text_color = self.hex_to_bgr(NUMBERING_TEXT_COLOR)

        cv2.circle(img, (x, y), radius, bg_color, -1, cv2.LINE_AA)
        border_color = tuple(min(255, c + 40) for c in bg_color)
        cv2.circle(img, (x, y), radius, border_color,
                   NUMBERING_BORDER_WIDTH, cv2.LINE_AA)

        text = str(number)
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = max(0.3, NUMBERING_FONT_SIZE / 30.0)
        thickness = max(1, NUMBERING_BORDER_WIDTH)
        (text_w, text_h), baseline = cv2.getTextSize(
            text, font, font_scale, thickness)
        text_x = x - text_w // 2
        text_y = y + text_h // 2
        cv2.putText(img, text, (text_x, text_y), font, font_scale,
                    text_color, thickness, cv2.LINE_AA)
        return img

    def reset_numbering(self):
        self.numbering_counter = 1

    def set_numbering_counter(self, value):
        self.numbering_counter = max(1, int(value))

    def get_next_number(self):
        return self.numbering_counter

    def reset(self):
        self.current_image = np.array(self.original_image, copy=True)
        return self.current_image
