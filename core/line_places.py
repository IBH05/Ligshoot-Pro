"""Recortar cada renglón y situar sus palabras, sin dar rodeos.

Hace lo mismo que RapidOCR, que deforma la imagen y multiplica matrices punto
por punto aunque el renglón esté recto, como casi siempre en una pantalla. En
una pantalla entera eso costaba más de 100 ms.
"""

import cv2
import numpy as np


def _straight(box):
    """(x1, y1, x2, y2) si la caja no está inclinada; si no, None."""
    (ax, ay), (bx, by), (cx, cy), (dx, dy) = box.tolist()
    if ax == dx and bx == cx and ay == by and cy == dy and ax < bx and ay < dy:
        return int(ax), int(ay), int(bx), int(dy)
    return None


def cut(image, boxes):
    """La imagen de cada caja; los renglones verticales salen tumbados."""
    from rapidocr.utils.process_img import get_rotate_crop_image
    found = []
    for box in boxes:
        flat = _straight(box)
        if flat is None:
            found.append(get_rotate_crop_image(image, box.copy()))
            continue
        x1, y1, x2, y2 = flat
        part = image[y1:y2, x1:x2]
        found.append(np.rot90(part) if (y2 - y1) / (x2 - x1) >= 1.5 else part)
    return found


def _spans(text, info, width):
    """[(palabra, seguridad, x1, x2)] dentro de un renglón de ese ancho.

    El chino y el japonés van letra a letra: no separan las palabras.
    """
    from rapidocr.ch_ppocr_rec.typings import WordType
    if not text or not info.line_txt_len:
        return []
    step = width / info.line_txt_len
    widths = [(places[-1] - places[0]) * step / (len(places) - 1)
              for places in info.word_cols if len(places) > 1]
    half = (sum(widths) / len(widths) if widths else width / len(text)) / 2
    whole = all(kind is WordType.EN_NUM for kind in info.word_types)
    spans = []
    for word, places, scores in zip(info.words, info.word_cols, info.char_confs):
        groups = ([("".join(word), sum(scores) / len(scores), places)] if whole else
                  [(letter, score, [place]) for letter, score, place in zip(word, scores, places)])
        for content, score, group in groups:
            spans.append([content, score, max(int((group[0] + 0.5) * step - half), 0),
                          min(int((group[-1] + 0.5) * step + half), width)])
    for left, right in zip(spans, spans[1:]):       # sin pisarse
        if left[3] > right[2]:
            left[3] = right[2] = (left[3] + right[2]) / 2
    return spans


def _corners(box, flat, width, height, spans):
    """Las cuatro esquinas de cada tramo en la imagen original."""
    if flat:
        left, top, _, bottom = flat
        return [[[int(left + x1), top], [int(left + x2), top],
                 [int(left + x2), bottom], [int(left + x1), bottom]]
                for _, _, x1, x2 in spans]
    points = np.array([[[x1, 0], [x2, 0], [x2, height], [x1, height]]
                       for _, _, x1, x2 in spans], np.float32)
    sides = np.linalg.norm(box[0] - box[1]), np.linalg.norm(box[0] - box[3])
    across, down = int(sides[0]), int(sides[1])
    if down / max(across, 1) >= 1.5:        # estaba tumbado: se vuelve a levantar
        points = np.stack([across - points[..., 1], points[..., 0]], -1)
    target = np.array([[0, 0], [across, 0], [across, down], [0, down]], np.float32)
    back = cv2.getPerspectiveTransform(target, box.astype(np.float32))
    return cv2.perspectiveTransform(points.reshape(-1, 1, 2), back).reshape(-1, 4, 2).astype(int).tolist()


def place_words(images, boxes, found, _turned=None):
    """Como `calc_word_boxes` de RapidOCR: ((palabra, seguridad, esquinas), ...)."""
    lines = []
    for image, box, text, info in zip(images, boxes, found.txts, found.word_results):
        height, width = image.shape[:2]
        spans = _spans(text, info, width)
        flat = _straight(box)
        if flat and (flat[3] - flat[1]) / (flat[2] - flat[0]) >= 1.5:
            flat = None
        corners = _corners(box, flat, width, height, spans) if spans else []
        lines.append(tuple((word, score, place)
                           for (word, score, _, _), place in zip(spans, corners)))
    return tuple(lines)
