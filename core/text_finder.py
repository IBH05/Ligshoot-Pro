"""Buscador de renglones con OpenVINO, a 8 bits.

Hace lo mismo que el `text_det` de RapidOCR, con la misma entrada y salida: el
modelo encuentra lo mismo en la mitad de tiempo y ya trae dentro la preparación
de la imagen. Lo genera tools/ocr_cuantizar.py.

Además mira dos veces lo que hace falta: encoger una captura grande a 1.280
píxeles dejaba sin leer la letra pequeña (en una pantalla 4K, más de la mitad).
Si en la primera vista la letra sale pequeña, la segunda la mira de cerca, por
franjas para no gastar más memoria. Medido con tools/ocr_pantallas.py.
"""

import math
import os
from pathlib import Path

import cv2
import numpy as np

from core import stopping

LIGHT = Path(__file__).resolve().parent / "models" / "PP-OCRv6_det_small_int8.xml"
STEP = 32       # la red necesita lados múltiplos de 32
CLOSE = 2560    # lado mayor de la segunda vista: con más apenas se encuentra más
SMALL = 15      # alto de caja, en la red, por debajo del que se escapan renglones
EDGE = 32       # píxeles que cada franja ve de sus vecinas
TITLE = 44      # de cerca, los más altos que esto salen en pedazos: vale la primera
FLAT = 12       # menos diferencia entre píxeles que esto es un fondo liso
EDGES, UNSEEN = 40, 0.012   # borde marcado, y qué parte de la imagen puede quedar sin mirar


def available(settings):
    """El de 8 bits solo vale si sale del mismo modelo que usa RapidOCR."""
    from core.line_reader import source
    if not LIGHT.is_file() or os.environ.get("QUICKSNAP_OCR_FULL"):
        return False
    import openvino as ov
    origin = ov.Core().read_model(LIGHT).get_rt_info()["quicksnap_origin"].value
    return origin == source(settings)[1]


class TextFinder:
    def __init__(self, settings):
        import openvino as ov
        from rapidocr.ch_ppocr_det.utils import DBPostProcess

        self.limit = settings.limit_side_len    # hasta aquí, de una vez
        self._boxes = DBPostProcess(
            thresh=settings.thresh, box_thresh=settings.box_thresh,
            max_candidates=settings.max_candidates, unclip_ratio=settings.unclip_ratio,
            use_dilation=settings.use_dilation, score_mode=settings.score_mode)
        core = ov.Core()
        self._run = core.compile_model(core.read_model(LIGHT), "CPU", {
            "INFERENCE_PRECISION_HINT": "f32", "PERFORMANCE_HINT": "LATENCY",
            # Cada captura mide distinto: guardar las preparaciones solo ocupa.
            "CPU_RUNTIME_CACHE_CAPACITY": "0"}).create_infer_request()

    def __call__(self, image):
        from rapidocr.ch_ppocr_det.main import TextDetector
        from rapidocr.ch_ppocr_det.utils import TextDetOutput
        boxes, scores = self._look(image, self.limit)
        side = self._closer(image, boxes)
        if side:
            boxes, scores = _join(self._look(image, side), (boxes, scores),
                                  TITLE * max(image.shape[:2]) / side)
        if not len(boxes):
            return TextDetOutput()
        return TextDetOutput(image, TextDetector.sorted_boxes(boxes), list(scores))

    def _closer(self, image, boxes):
        """Lado mayor de la segunda vista, o None si la primera basta."""
        side = max(image.shape[:2])
        if side <= self.limit:
            return None
        scale = self.limit / side
        tall = (boxes[:, :, 1].max(1) - boxes[:, :, 1].min(1)) * scale
        # Con que una parte sea pequeña, habrá otras que no se ven; más aún si se
        # ha encogido a la mitad.
        usual = np.percentile(tall, 35 if scale > 0.6 else 20) if len(tall) else SMALL
        if usual >= SMALL and not _unseen(image, boxes, scale):
            return None
        return min(side, CLOSE)

    def _look(self, image, limit):
        """(cajas, seguridades) mirando la imagen encogida a ese lado mayor."""
        height, width = image.shape[:2]
        size = _fit(height, width, limit)
        if size is None:
            return np.zeros((0, 4, 2), np.float32), []
        small = image if size == (height, width) else cv2.resize(image, size[::-1])
        boxes, scores = self._boxes(self._map(small), (height, width))
        return boxes.reshape(-1, 4, 2), scores

    def _map(self, image):
        """Lo probable que es cada píxel de ser texto, franja a franja."""
        height, width = image.shape[:2]
        if max(height, width) <= self.limit:
            return self._infer(image)
        found = np.zeros((1, 1, height, width), np.float32)
        # Ninguna franja mayor que la primera vista: es lo que marca la memoria.
        tallest = self.limit * 736 // max(width, self.limit) // STEP * STEP
        count = max(1, math.ceil((height - 2 * EDGE) / (tallest - 2 * EDGE)))
        step = math.ceil((height - 2 * EDGE) / count / STEP) * STEP
        for i in range(count):
            stopping.check()
            top = max(0, min(i * step, height - step - 2 * EDGE))
            band = image[top:top + step + 2 * EDGE]
            if int(np.ptp(band, axis=(0, 1)).max()) < FLAT:
                continue
            start = EDGE if i else 0        # ese borde ya lo vio la anterior
            found[0, 0, top + start:top + len(band)] = self._infer(band)[0, 0, start:]
        return found

    def _infer(self, image):
        self._run.infer([np.ascontiguousarray(image[None])])
        return self._run.get_output_tensor(0).data


def _fit(height, width, limit):
    """(alto, ancho) para la red, o None si la imagen es demasiado fina."""
    ratio = min(1.0, limit / max(height, width))
    size = tuple(round(int(side * ratio) / STEP) * STEP for side in (height, width))
    return size if min(size) else None


def _unseen(image, boxes, scale):
    """¿Queda, fuera de las cajas, bastante dibujo que podría ser letra?"""
    height, width = (max(1, round(side * scale)) for side in image.shape[:2])
    small = cv2.cvtColor(cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA),
                         cv2.COLOR_BGR2GRAY)
    edges = (cv2.morphologyEx(small, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)) > EDGES)
    edges = edges.astype(np.uint8)
    for box in boxes:
        cv2.fillPoly(edges, [(box * scale).astype(np.int32)], 0)
    return edges.mean() > UNSEEN


def _join(close, far, title):
    """De cerca, la letra normal; de la primera vista, los títulos."""
    boxes, scores = close
    spans = np.concatenate([boxes.min(1), boxes.max(1)], 1)
    tall, middle = spans[:, 3] - spans[:, 1], (spans[:, 1] + spans[:, 3]) / 2
    keep, added = np.ones(len(boxes), bool), []
    for i, box in enumerate(far[0]):
        (x1, y1), (x2, y2) = box.min(0), box.max(0)
        high = y2 - y1
        if min(high, x2 - x1) < title:
            continue
        across = np.clip(np.minimum(spans[:, 2], x2) - np.maximum(spans[:, 0], x1), 0, None)
        down = np.clip(np.minimum(spans[:, 3], y2) - np.maximum(spans[:, 1], y1), 0, None)
        shared = across * down
        # Varios renglones pequeños juntos parecen un título desde lejos.
        if shared[tall < 0.5 * high].sum() > 0.3 * (x2 - x1) * high:
            continue
        # Los pedazos del título sobran; un renglón pegado a su borde, no.
        piece = (tall > 0.4 * high) | (abs(middle - (y1 + y2) / 2) < 0.3 * high)
        keep &= ~(piece & (shared > 0.5 * tall * (spans[:, 2] - spans[:, 0])))
        added.append(i)
    return (np.concatenate([boxes[keep], far[0][added]]),
            [s for s, k in zip(scores, keep) if k] + [far[1][i] for i in added])
