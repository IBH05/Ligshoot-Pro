"""Captura del escritorio completo con mss (coordenadas en píxeles físicos)."""

import cv2
import mss
import numpy as np


def grab_desktop():
    """Devuelve (imagen BGR del escritorio virtual, (izquierda, arriba))."""
    with mss.mss() as sct:
        monitor = sct.monitors[0]
        frame = np.asarray(sct.grab(monitor))
    return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR), (monitor["left"], monitor["top"])


def crop(image, x1, y1, x2, y2):
    """Recorte acotado a la imagen; None si queda vacío."""
    h, w = image.shape[:2]
    left, right = sorted((int(x1), int(x2)))
    top, bottom = sorted((int(y1), int(y2)))
    left, right = max(0, left), min(w, right)
    top, bottom = max(0, top), min(h, bottom)
    if right <= left or bottom <= top:
        return None
    return np.array(image[top:bottom, left:right], copy=True)
