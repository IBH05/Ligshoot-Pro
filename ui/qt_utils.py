"""
Qt image helpers.
"""

import cv2
import numpy as np
from PyQt6.QtGui import QImage, QPixmap


def numpy_to_qimage(image):
    """Convert a BGR / BGRA / grayscale numpy array into a *copied* QImage."""
    if image is None:
        return QImage()
    if image.ndim == 2:
        array = np.ascontiguousarray(image)
        h, w = array.shape
        return QImage(array.data, w, h, w, QImage.Format.Format_Grayscale8).copy()

    if image.shape[2] == 4:
        array = np.ascontiguousarray(cv2.cvtColor(image, cv2.COLOR_BGRA2RGBA))
        h, w, ch = array.shape
        return QImage(array.data, w, h, ch * w,
                      QImage.Format.Format_RGBA8888).copy()

    array = np.ascontiguousarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    h, w, ch = array.shape
    return QImage(array.data, w, h, ch * w,
                  QImage.Format.Format_RGB888).copy()


def numpy_to_qpixmap(image):
    return QPixmap.fromImage(numpy_to_qimage(image))
