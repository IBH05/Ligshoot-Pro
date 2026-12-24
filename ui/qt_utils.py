"""Conversión entre arrays BGR de numpy y QImage."""

import numpy as np
from PyQt6.QtGui import QImage


def to_qimage(image):
    """BGR -> QImage (con copia propia de los datos)."""
    data = np.ascontiguousarray(image)
    h, w = data.shape[:2]
    return QImage(data.data, w, h, 3 * w, QImage.Format.Format_BGR888).copy()


def to_array(qimage):
    """QImage -> BGR."""
    converted = qimage.convertToFormat(QImage.Format.Format_BGR888)
    w, h, stride = converted.width(), converted.height(), converted.bytesPerLine()
    buffer = converted.constBits()
    buffer.setsize(converted.sizeInBytes())
    rows = np.frombuffer(buffer, dtype=np.uint8).reshape(h, stride)
    return rows[:, :w * 3].reshape(h, w, 3).copy()
