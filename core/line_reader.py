"""Lector de renglones con OpenVINO: uno por núcleo en lugar de por tandas.

RapidOCR lee de seis en seis, rellena todos hasta el más largo y busca la letra
más probable entre 18.710 fuera del modelo, en un solo hilo. Aquí cada renglón
va por su cuenta, del más largo al más corto, y el modelo a 8 bits ya da la letra.
"""

import math
import os
from pathlib import Path

import cv2
import numpy as np

from core import stopping

# Algunos Xeon anuncian AMX, pero Windows no deja usarlo sin pedirlo y OpenVINO
# cierra el programa a 8 bits. Donde sí funciona, sin él va más rápido. Hay que
# decirlo antes de cargar la librería.
os.environ.setdefault("ONEDNN_MAX_CPU_ISA", "AVX512_CORE_FP16")

LIGHT = Path(__file__).resolve().parent / "models" / "PP-OCRv6_rec_small_int8.xml"
HEIGHT = 48
SHORTEST = 128      # con menos ya confunde alguna letra suelta
STEP = 32           # anchos redondeados: menos tamaños distintos que preparar
MAX_STREAMS = 8     # más núcleos apenas ganan y cada uno ocupa memoria


def _load(core, settings):
    """El modelo a 8 bits si sale de ese mismo original; si no, el original.

    El de 8 bits lo hace tools/ocr_cuantizar.py: acierta lo mismo y lee entre
    1,4 y 2 veces más rápido (tools/ocr_renglones.py).
    """
    if LIGHT.is_file() and not os.environ.get("QUICKSNAP_OCR_FULL"):
        model = core.read_model(LIGHT)
        if model.get_rt_info()["quicksnap_origin"].value == source(settings)[1]:
            return model
    return core.read_model(_original(settings))


def source(settings):
    """(dirección, SHA-256) del modelo que usa RapidOCR."""
    from rapidocr.inference_engine.base import FileInfo
    from rapidocr.inference_engine.openvino import OpenVINOInferSession
    info = OpenVINOInferSession.get_model_url(FileInfo(
        engine_type=settings.engine_type, ocr_version=settings.ocr_version,
        task_type=settings.task_type, lang_type=settings.lang_type,
        model_type=settings.model_type))
    return info["model_dir"], info["SHA256"]


def _original(settings):
    """Su archivo; si no viene con la librería, lo descarga."""
    import rapidocr
    from rapidocr.utils.download_file import DownloadFile, DownloadFileInput
    from rapidocr.utils.log import logger
    url, sha256 = source(settings)
    folder = Path(settings.get("model_root_dir") or Path(rapidocr.__file__).parent / "models")
    path = folder / Path(url).name
    DownloadFile.run(DownloadFileInput(file_url=url, sha256=sha256, save_path=path, logger=logger))
    return path


def _cores(core):
    """Núcleos de verdad: los hilos dobles no leen más deprisa."""
    try:
        probe = core.get_property("CPU", "RANGE_FOR_STREAMS")[1]
    except Exception:  # noqa: BLE001 - solo afina la velocidad
        probe = os.cpu_count() or 4
    return max(1, min(MAX_STREAMS, probe))


class LineReader:
    """Hace lo mismo que el `text_rec` de RapidOCR, con la misma entrada y salida."""

    def __init__(self, settings):
        import openvino as ov
        from rapidocr.ch_ppocr_rec.utils import CTCLabelDecode

        core = ov.Core()
        model = _load(core, settings)
        letters = model.get_rt_info()["framework"]["character"].value.splitlines()
        self._decode = CTCLabelDecode(character=letters)
        self._chosen = len(model.outputs) == 2      # (letra, seguridad) ya elegidas
        streams = _cores(core)
        compiled = core.compile_model(model, "CPU", {
            "NUM_STREAMS": str(streams), "INFERENCE_NUM_THREADS": str(streams),
            "INFERENCE_PRECISION_HINT": "f32",
            # Renglones parecidos van seguidos: con pocos tamaños a mano basta.
            "CPU_RUNTIME_CACHE_CAPACITY": "64"})
        self._queue = ov.AsyncInferQueue(compiled, streams)
        self._queue.set_callback(self._store)
        self._found = {}

    def _store(self, request, item):
        # Corre en el hilo que acaba de leer: se busca la letra en paralelo.
        index, ratio, width = item
        if self._chosen:
            letters, scores = (request.get_output_tensor(i).data[None].copy() for i in (0, 1))
        else:
            likely = request.get_output_tensor(0).data
            letters = likely.argmax(axis=-1)
            scores = np.take_along_axis(likely, letters[..., None], -1)[..., 0]
        self._found[index] = letters, scores, ratio, width

    def __call__(self, args):
        from rapidocr.ch_ppocr_rec.typings import TextRecOutput
        images = [args.img] if isinstance(args.img, np.ndarray) else args.img
        self._found = {}
        ratios = [image.shape[1] / image.shape[0] for image in images]
        try:
            for index in sorted(range(len(images)), key=lambda i: -ratios[i]):
                stopping.check()
                data = _prepare(images[index], ratios[index])
                self._queue.start_async([data], (index, ratios[index], data.shape[3]))
        finally:
            self._queue.wait_all()
        rows, words = [], []
        for index in range(len(images)):
            letters, scores, ratio, width = self._found[index]
            row, word = self._decode((letters, scores), args.return_word_box,
                                     wh_ratio_list=[ratio], max_wh_ratio=width / HEIGHT)
            rows += row
            words += word if args.return_word_box else [None]
        self._found = {}
        texts, scores = zip(*rows)
        return TextRecOutput(images, texts, scores, tuple(words), 0.0)


def reread(reader, args, indexes):
    """[(texto, seguridad, palabras)] de solo esos renglones."""
    found = reader(type(args)([args.img[i] for i in indexes], args.return_word_box))
    return list(zip(found.txts, found.scores, found.word_results))


def _prepare(image, ratio):
    """Renglón a 48 px de alto y de -1 a 1, con el sobrante en gris."""
    width = math.ceil(HEIGHT * ratio)
    full = max(SHORTEST, math.ceil(width / STEP) * STEP)
    resized = cv2.resize(image, (width, HEIGHT)).astype(np.float32)
    data = np.zeros((1, 3, HEIGHT, full), np.float32)
    data[0, :, :, :width] = resized.transpose(2, 0, 1) / 127.5 - 1
    return data
