"""Archivos de captura: nombres, lectura y escritura."""

from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from config import IMAGE_EXTENSIONS, SCREENSHOT_PREFIX


def new_capture_path(folder, extension=".png"):
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    return Path(folder) / f"{SCREENSHOT_PREFIX}_{stamp}{extension}"


def edited_path(source, folder):
    """Ruta para la versión editada: nunca sobrescribe la captura original."""
    stem = Path(source).stem if source else new_capture_path(folder).stem
    candidate = Path(folder) / f"{stem}_editada.png"
    index = 2
    while candidate.exists():
        candidate = Path(folder) / f"{stem}_editada_{index}.png"
        index += 1
    return candidate


def read_image(path):
    """Lee una imagen como BGR (admite rutas con acentos). None si falla."""
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
        return cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    except (OSError, cv2.error):
        return None


def write_image(path, image):
    path = Path(path)
    if path.suffix.lower() not in IMAGE_EXTENSIONS:
        path = path.with_name(path.name + ".png")
    path.parent.mkdir(parents=True, exist_ok=True)
    ext = path.suffix.lower()
    params = []
    if ext in (".jpg", ".jpeg"):
        params = [cv2.IMWRITE_JPEG_QUALITY, 95]
    elif ext == ".webp":
        params = [cv2.IMWRITE_WEBP_QUALITY, 95]
    ok, buffer = cv2.imencode(ext, image, params)
    if not ok:
        raise OSError(f"No se pudo codificar la imagen como {ext}")
    path.write_bytes(buffer.tobytes())
    return path


def list_images(folder, query=""):
    """Imágenes de la carpeta, de la más reciente a la más antigua."""
    query = query.strip().lower()
    found = []
    try:
        for path in Path(folder).iterdir():
            if path.suffix.lower() not in IMAGE_EXTENSIONS or not path.is_file():
                continue
            modified = path.stat().st_mtime
            shown = datetime.fromtimestamp(modified).strftime("%d/%m/%Y %H:%M")
            if query in path.name.lower() or query in shown:
                found.append((modified, path))
    except OSError:
        return []
    return [path for _, path in sorted(found, reverse=True)]
