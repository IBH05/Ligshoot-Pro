"""Operaciones de imagen sobre arrays BGR, sin dependencia de la interfaz."""

import cv2
import numpy as np


def pixelate(region, strength):
    """Bloques de color; `strength` es el tamaño del bloque en píxeles."""
    h, w = region.shape[:2]
    block = max(4, int(strength))
    small = cv2.resize(region, (max(1, w // block), max(1, h // block)),
                       interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)


def blur(region, strength):
    """Desenfoque fuerte: reduce antes de suavizar para no dejar texto legible."""
    h, w = region.shape[:2]
    factor = max(4, int(strength))
    small = cv2.resize(region, (max(1, w // factor), max(1, h // factor)),
                       interpolation=cv2.INTER_AREA)
    small = cv2.GaussianBlur(small, (5, 5), 0)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def stroke_mask(shape, points, brush):
    mask = np.zeros(shape[:2], dtype=np.uint8)
    pts = np.array(points, dtype=np.int32).reshape(-1, 2)
    if len(pts) == 1:
        cv2.circle(mask, tuple(map(int, pts[0])), max(1, brush // 2), 255, -1)
    else:
        cv2.polylines(mask, [pts], False, 255, max(1, int(brush)), cv2.LINE_AA)
    return mask


def lasso_mask(shape, points):
    mask = np.zeros(shape[:2], dtype=np.uint8)
    cv2.fillPoly(mask, [np.array(points, dtype=np.int32)], 255)
    return mask


def inpaint(image, mask, radius=5):
    """Rellena la máscara a partir del entorno (borrador mágico)."""
    return cv2.inpaint(image, mask, radius, cv2.INPAINT_TELEA)


def remove_background(image):
    """Sustituye el fondo por blanco. Requiere rembg (opcional)."""
    try:
        from rembg import remove
    except ImportError as exc:
        raise RuntimeError(
            "Falta rembg. Instálalo con: pip install rembg onnxruntime") from exc
    rgba = np.asarray(remove(cv2.cvtColor(image, cv2.COLOR_BGR2RGB)))
    if rgba.ndim != 3 or rgba.shape[2] != 4:
        raise RuntimeError("Resultado inesperado al quitar el fondo")
    alpha = rgba[:, :, 3:4].astype(np.float32) / 255.0
    flat = rgba[:, :, :3] * alpha + 255.0 * (1.0 - alpha)
    return cv2.cvtColor(flat.astype(np.uint8), cv2.COLOR_RGB2BGR)


def read_qr(image):
    """Textos de los códigos QR visibles."""
    try:
        ok, texts, _, _ = cv2.QRCodeDetector().detectAndDecodeMulti(image)
    except cv2.error:
        return []
    return [t for t in texts if t] if ok else []
