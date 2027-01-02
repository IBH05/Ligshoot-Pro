"""OCR local. "precise" usa RapidOCR (PP-OCRv6); "fast", el de Windows.

Los dos devuelven {"text", "boxes", "segments"} en píxeles de imagen: `boxes`
son renglones completos y `segments` [(texto, caja)] no une columnas separadas.
Llamar fuera del hilo de la interfaz.
"""

import asyncio
import importlib.util
import hashlib
import logging
import re
import sys
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

from core import capture, line_places, stopping, text_finder
from core.line_reader import LineReader, reread

# OpenVINO manda datos de uso a Google Analytics solo con importarlo. Sin este
# paquete usa su sustituto, que no envía nada.
sys.modules["openvino_telemetry"] = None

log = logging.getLogger(__name__)
# Con todos los núcleos, onnxruntime va varias veces más lento que con cuatro.
THREADS = 4
# El modelo principal no lee cirílico: deja renglones en blanco o los lee con
# poca seguridad. Esos se vuelven a leer con el eslavo.
# KEEP es el mínimo para darlo por texto y TRUST, para preferir el eslavo.
SURE, TRUST, KEEP = 0.95, 0.8, 0.5
_CYRILLIC = re.compile("[\u0400-\u04ff]")
_CJK = re.compile("[\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]")
# Letras cirílicas que se dibujan igual que una latina.
_TWINS = str.maketrans("АВЕКМНОРСТХаеорсух", "ABEKMHOPCTXaeopcyx")
_rapid = None
_slavic = None
CACHE_SIZE = 8
_cache = OrderedDict()      # huella de la imagen -> (líneas, fragmentos)
_cache_lock = threading.Lock()
_read_lock = threading.Lock()
backend = ""                # motor que está usando RapidOCR
_lock = threading.Lock()


def precise_available():
    return all(importlib.util.find_spec(n) for n in ("rapidocr", "onnxruntime"))


def recognize(image, language="", region=None, engine="precise"):
    """`region` es (x1, y1, x2, y2). `language` solo afecta al OCR de Windows."""
    # Una lectura a la vez: si la misma imagen ya se está leyendo por
    # adelantado, se espera a ese resultado en lugar de repetirla.
    with _read_lock:
        return _recognize(image, language, region, engine)


def _recognize(image, language, region, engine):
    offset_x = offset_y = 0
    if region:
        offset_x, offset_y = max(0, region[0]), max(0, region[1])
        image = capture.crop(image, *region)
        if image is None:
            return {"text": "", "boxes": [], "segments": [], "words": []}

    # Traducir, censurar y leer la misma imagen no repite el reconocimiento.
    key = (hashlib.blake2b(np.ascontiguousarray(image), digest_size=16).digest(),
           image.shape, language, engine)
    with _cache_lock:
        cached = _cache.get(key)
    lines, segments, words = cached or (None, None, [])
    # Un idioma elegido a mano (p. ej. japonés) solo lo entiende Windows.
    precise = engine == "precise" and not language and precise_available()
    if lines is None and precise:
        try:
            words = []
            pieces = _rapid_lines(image, words)
            lines, segments = join_rows(pieces), join_rows(pieces, max_gap=1.2)
            _remember(key, lines, segments, words)
        except stopping.Stopped:
            raise
        except Exception:  # noqa: BLE001 - p. ej. modelos sin descargar
            log.exception("Falló el OCR preciso; se usa el de Windows")
    if lines is None:
        words = []
        lines = segments = _windows_lines(image, language, words)
        if not precise:     # el respaldo por un fallo no se guarda
            _remember(key, lines, segments, words)

    def place(items):
        return [(text, (x + offset_x, y + offset_y, w, h))
                for text, (x, y, w, h) in items]

    return {
        "text": "\n".join(text for text, _ in lines),
        "boxes": [box for _, box in place(lines)],
        "segments": place(segments),
        "words": place(words),
    }


def _remember(key, lines, segments, words):
    with _cache_lock:
        _cache[key] = (lines, segments, words)
        if len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)


def warm_up():
    """Carga los modelos en segundo plano para que el primer uso no espere."""
    def load():
        try:
            # Con texto: sin él solo arranca el detector, no el lector.
            image = np.full((64, 256, 3), 255, np.uint8)
            cv2.putText(image, "QuickSnap 123", (8, 42),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0), 2)
            _rapid_lines(image, [])
        except Exception:  # noqa: BLE001 - al usarlo habrá respaldo
            log.exception("No se pudo preparar el OCR preciso")

    if precise_available():
        threading.Thread(target=load, daemon=True).start()


def join_rows(pieces, max_gap=None):
    """Une los fragmentos (texto, caja) que comparten renglón, de izq. a der.

    `max_gap` es el hueco máximo, en alturas de letra, para considerarlos uno.
    """
    rows = []
    for text, box in sorted(pieces, key=lambda p: p[1][1] + p[1][3] / 2):
        center = box[1] + box[3] / 2
        if rows:
            _, y, _, h = rows[-1][-1][1]
            if abs(center - (y + h / 2)) < 0.5 * min(h, box[3]):
                rows[-1].append((text, box))
                continue
        rows.append([(text, box)])
    lines = []
    if max_gap is not None:
        split = []
        for row in rows:
            row.sort(key=lambda p: p[1][0])
            split.append([row[0]])
            for piece in row[1:]:
                _, (x, _, w, h) = split[-1][-1]
                if piece[1][0] - (x + w) > max_gap * h:
                    split.append([])
                split[-1].append(piece)
        rows = split
    for row in rows:
        row.sort(key=lambda p: p[1][0])
        left = min(b[0] for _, b in row)
        top = min(b[1] for _, b in row)
        right = max(b[0] + b[2] for _, b in row)
        bottom = max(b[1] + b[3] for _, b in row)
        separator = "  " if max_gap is None else " "
        lines.append((separator.join(t for t, _ in row),
                      (left, top, right - left, bottom - top)))
    return lines


def _limit_openvino_memory():
    """Sin caché de formas: cada tamaño de captura nuevo dejaba unos 50 MB.

    En las mediciones pasó de 1,7 GB a 0,9 GB casi sin perder velocidad.
    RapidOCR no deja configurarlo, así que se añade a lo que él prepara.
    """
    from rapidocr.inference_engine.openvino.device_config import CPUConfig
    if not getattr(CPUConfig, "_quicksnap", False):
        original = CPUConfig.get_config
        CPUConfig.get_config = lambda self: {
            **original(self), "CPU_RUNTIME_CACHE_CAPACITY": "0"}
        CPUConfig._quicksnap = True


def _build(backend, overrides=None, detector=True):
    from rapidocr import (EngineType, LangRec, ModelType, OCRVersion, RapidOCR)
    params = {
            "Global.log_level": "critical",
            "Global.use_cls": False,          # el texto de pantalla no gira
            "Global.text_score": 0.0,         # los dudosos se filtran aquí
            "Global.max_side_len": 100_000,   # los recortes, sin encoger una 4K
            "Det.limit_type": "max",
            "Det.limit_side_len": 1280,     # con menos se pierde texto pequeño
            # La 6 usa un solo modelo para chino, japonés y unos 50 idiomas
            # latinos, y viene con la librería: no hay que descargarlo. Frente
            # a la 5 latina acierta más letra pequeña y código (ver
            # tools/ocr_bench.py), a cambio de perder algún «¡».
            "Rec.lang_type": LangRec.CH,
            "Rec.ocr_version": OCRVersion.PPOCRV6,
            "Rec.model_type": ModelType.SMALL,
            "Det.ocr_version": OCRVersion.PPOCRV6,
            "Det.model_type": ModelType.SMALL,
    }
    if backend == "openvino":       # 2-4 veces más rápido en CPU Intel y AMD
        _limit_openvino_memory()
        for stage in ("Det", "Cls", "Rec"):
            params[f"{stage}.engine_type"] = EngineType.OPENVINO
    else:
        params["EngineConfig.onnxruntime.intra_op_num_threads"] = THREADS
    engine = RapidOCR(params={**params, **(overrides or {})})
    if backend == "openvino":       # varios renglones a la vez
        with ThreadPoolExecutor(1) as other:    # los dos modelos a la vez
            loading = other.submit(_load_finder, engine) if detector else None
            engine.text_rec = LineReader(engine.cfg.Rec)
            if loading:
                loading.result()
    engine.crop_text_regions = line_places.cut
    engine.calc_word_boxes = line_places.place_words
    return engine


def _load_finder(engine):
    """Quién busca los renglones: el de 8 bits o, si no vale, el de RapidOCR."""
    try:
        if text_finder.available(engine.cfg.Det):
            engine.text_det = text_finder.TextFinder(engine.cfg.Det)
            return
    except Exception:  # noqa: BLE001 - el original siempre está
        log.warning("Falló el buscador de renglones a 8 bits", exc_info=True)
    engine._load_det_model()


def _engine():
    global _rapid, backend
    if _rapid is None:
        try:
            _rapid, backend = _build("openvino"), "openvino"
        except Exception:  # noqa: BLE001 - sin OpenVINO o CPU no admitida
            log.warning("OpenVINO no disponible; se usa ONNX Runtime", exc_info=True)
            _rapid, backend = _build("onnxruntime"), "onnxruntime"
    return _rapid


def _box(points):
    xs, ys = [float(p[0]) for p in points], [float(p[1]) for p in points]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _slavic_reader():
    """Lector de ruso, ucraniano, bielorruso e inglés. Se crea si hace falta."""
    global _slavic
    if _slavic is None:
        from rapidocr import LangRec, ModelType, OCRVersion
        _engine()       # decide entre OpenVINO y ONNX Runtime
        _slavic = _build(backend, {"Rec.lang_type": LangRec.ESLAV,
                                   "Rec.ocr_version": OCRVersion.PPOCRV5,
                                   "Rec.model_type": ModelType.MOBILE},
                         detector=False)._load_rec_model()
    return _slavic


class _TwoAlphabets:
    """El lector principal, y el eslavo solo para los renglones que deja en duda."""

    def __init__(self, reader):
        self.reader = reader

    def __call__(self, args):
        found = self.reader(args)
        doubtful = [i for i, (text, score) in enumerate(zip(found.txts, found.scores))
                    if score < SURE or not text.strip()]
        if not doubtful:
            return found
        rows = list(zip(found.txts, found.scores, found.word_results))
        try:
            if self._review(args, rows, doubtful):
                # Hay cirílico: el principal también pudo leer otro renglón con
                # letras latinas parecidas y quedarse tan seguro.
                self._review(args, rows, [i for i, (text, _, _) in enumerate(rows)
                                          if i not in doubtful and not _CJK.search(text)])
        except stopping.Stopped:
            raise
        except Exception:  # noqa: BLE001 - p. ej. sin poder bajar el modelo
            log.warning("Sin lector de cirílico", exc_info=True)
        found.txts, found.scores, found.word_results = zip(*rows)
        return found

    @staticmethod
    def _review(args, rows, indexes):
        """Relee esos renglones; True si alguno estaba en cirílico."""
        if not indexes:
            return False
        changed = False
        for i, row in zip(indexes, reread(_slavic_reader(), args, indexes)):
            if row[1] >= TRUST and _mostly_cyrillic(row[0]):
                rows[i], changed = row, True
        return changed


def _read_rows(engine, image, words):
    """[(texto, caja, seguridad, palabras)] de todo lo que detecta `engine`."""
    result = engine(image, return_word_box=words)
    if result.txts is None:
        return []
    found = result.word_results if words else None
    rows = []
    for i, (text, points, score) in enumerate(
            zip(result.txts, result.boxes, result.scores)):
        pieces = [(word, _box(p)) for word, _score, p in found[i]
                  if p is not None and word] if found else []
        if _mostly_cyrillic(text):
            text = _latin_twins(text)
            pieces = [(_latin_twins(word), place) for word, place in pieces]
        rows.append((text, _box(points), float(score), pieces))
    return rows


def _latin_twins(text):
    """«ESР32» con la Р cirílica vuelve a ser «ESP32»."""
    def fix(match):
        word = match.group()
        return word.translate(_TWINS) if re.search("[A-Za-z0-9]", word) else word
    return re.sub(r"\S+", fix, text)


def _mostly_cyrillic(text):
    letters = sum(c.isalpha() for c in text)
    cyrillic = len(_CYRILLIC.findall(text))
    return cyrillic >= 3 and cyrillic >= 0.4 * letters


def _rapid_lines(image, words=None):
    """Fragmentos (texto, caja) tal como los detecta RapidOCR."""
    with _lock:
        engine = _engine()
        if not isinstance(engine.text_rec, _TwoAlphabets):
            engine.text_rec = _TwoAlphabets(engine._load_rec_model())
        rows = _read_rows(engine, image, words is not None)
    rows = [row for row in rows if row[2] >= KEEP and row[0].strip()]
    if words is not None:
        words += [piece for row in rows for piece in row[3]]
    return [(text, box) for text, box, _, _ in rows]


# -- OCR de Windows ----------------------------------------------------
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


def _windows_lines(image, language, words=None):
    Language, PixelFormat, SoftwareBitmap, OcrEngine, DataWriter = _modules()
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

    lines = []
    for line in asyncio.run(run()).lines:
        rects = [word.bounding_rect for word in line.words]
        if words is not None:
            words += [(word.text, (r.x / scale, r.y / scale,
                                   r.width / scale, r.height / scale))
                      for word, r in zip(line.words, rects)]
        left = min(r.x for r in rects)
        top = min(r.y for r in rects)
        right = max(r.x + r.width for r in rects)
        bottom = max(r.y + r.height for r in rects)
        lines.append((line.text, (left / scale, top / scale,
                                  (right - left) / scale, (bottom - top) / scale)))
    return lines
