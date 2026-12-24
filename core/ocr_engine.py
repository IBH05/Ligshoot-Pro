"""OCR con el motor integrado de Windows (Windows.Media.Ocr): local y sin modelos."""

import asyncio

import cv2

from core import capture


def _modules():
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage.streams import DataWriter
        import winrt.windows.foundation  # noqa: F401  (necesario para await)
        import winrt.windows.foundation.collections  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "Falta el soporte de OCR. Instala: pip install -r requirements.txt") from exc
    return Language, BitmapPixelFormat, SoftwareBitmap, OcrEngine, DataWriter


def languages():
    """[(etiqueta, nombre)] de los idiomas de OCR instalados en Windows."""
    try:
        engine = _modules()[3]
        return [(lang.language_tag, lang.display_name)
                for lang in engine.available_recognizer_languages]
    except (RuntimeError, OSError):
        return []


def recognize(image, language="", region=None):
    """Devuelve {"text": str, "boxes": [(x, y, w, h), ...]} en píxeles de imagen.

    `region` es (x1, y1, x2, y2). Llamar fuera del hilo de la interfaz.
    """
    Language, PixelFormat, SoftwareBitmap, OcrEngine, DataWriter = _modules()
    offset_x = offset_y = 0
    if region:
        offset_x, offset_y = max(0, region[0]), max(0, region[1])
        image = capture.crop(image, *region)
        if image is None:
            return {"text": "", "boxes": []}

    engine = None
    if language:
        engine = OcrEngine.try_create_from_language(Language(language))
    engine = engine or OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError(
            "Windows no tiene ningún idioma de OCR instalado "
            "(Configuración > Hora e idioma > Idioma).")

    # El texto pequeño de pantalla se reconoce mucho mejor ampliado.
    h, w = image.shape[:2]
    limit = OcrEngine.max_image_dimension
    scale = min(2.0 if max(h, w) < 2000 else 1.0, limit / max(h, w))
    if scale != 1.0:
        image = cv2.resize(image, None, fx=scale, fy=scale,
                           interpolation=cv2.INTER_CUBIC)
    bgra = cv2.cvtColor(image, cv2.COLOR_BGR2BGRA)

    writer = DataWriter()
    writer.write_bytes(bgra.tobytes())
    bitmap = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), PixelFormat.BGRA8, bgra.shape[1], bgra.shape[0])

    async def run():
        return await engine.recognize_async(bitmap)

    lines, boxes = [], []
    for line in asyncio.run(run()).lines:
        lines.append(line.text)
        rects = [word.bounding_rect for word in line.words]
        left = min(r.x for r in rects)
        top = min(r.y for r in rects)
        right = max(r.x + r.width for r in rects)
        bottom = max(r.y + r.height for r in rects)
        boxes.append((left / scale + offset_x, top / scale + offset_y,
                      (right - left) / scale, (bottom - top) / scale))
    return {"text": "\n".join(lines), "boxes": boxes}
