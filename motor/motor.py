"""Motor de texto para la interfaz web: OCR y traducción sobre la imagen.

Habla por la entrada y salida estándar. Cada petición es una línea JSON seguida
de `bytes` bytes (imágenes RGBA o texto UTF-8); cada respuesta, igual.
"""

import json
import logging
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from PyQt6.QtCore import QRectF  # noqa: E402
from PyQt6.QtGui import QGuiApplication  # noqa: E402

from core import (image_translation, ocr_engine, offline_translation, privacy,  # noqa: E402
                  translator)
from ui import translate_render  # noqa: E402
from ui.text_layer import TextLayer  # noqa: E402

log = logging.getLogger("motor")
MAX_BYTES = 512 * 1024 * 1024
# La descarga va en su propio hilo: el canal sigue atendiendo y se consulta aparte.
_download = {"target": None, "percent": 0, "error": ""}


def _fetch(target):
    try:
        offline_translation.download(
            target, lambda percent: _download.update(percent=percent))
    except Exception as exc:  # noqa: BLE001 - se muestra al usuario
        log.exception("No se pudo descargar el modelo")
        _download["error"] = str(exc)
    finally:
        _download["target"] = None


def _status():
    return {"supported": offline_translation.supported(),
            "installed": {t: offline_translation.installed(t)
                          for t in offline_translation.MODELS},
            "size": offline_translation.MODEL_MB, **_download}


def _start_download(target):
    if target not in offline_translation.MODELS:
        raise ValueError("Solo hay modelos para inglés y español")
    if _download["target"] is None:     # una descarga cada vez
        _download.update(target=target, percent=0, error="")
        threading.Thread(target=_fetch, args=(target,), daemon=True).start()


def _images(payload, width, height, count):
    """Las `count` imágenes RGBA de la petición, en BGR."""
    size = width * height * 4
    if width < 1 or height < 1 or len(payload) != size * count:
        raise ValueError("La imagen llegó incompleta")
    return [np.frombuffer(payload, np.uint8, size, size * i)
            .reshape(height, width, 4)[:, :, 2::-1].copy() for i in range(count)]


def _rgba(image):
    out = np.full((*image.shape[:2], 4), 255, np.uint8)
    out[:, :, :3] = image[:, :, ::-1]
    return out.tobytes()


def _lines(segments, words):
    """Líneas con la x de cada frontera entre caracteres, para seleccionar."""
    return [{"text": line.text, "x": line.rect.x(), "y": line.rect.y(),
             "width": line.rect.width(), "height": line.rect.height(),
             "xs": line.xs}
            for line in TextLayer(segments, words).lines]


def handle(request, payload):
    """Devuelve (respuesta, bytes). La primera imagen es la que se puede leer."""
    command = request.get("cmd")
    if command == "ping":
        return {}, b""
    if command in ("status", "download"):
        if command == "download":
            _start_download(request.get("target"))
        return _status(), b""
    if command == "translate_text":
        # El texto viaja en los bytes: las cabeceras de la petición son ASCII.
        text = payload.decode("utf-8")
        result = translator.translate(text, request.get("target", "es"),
                                      bool(request.get("offline")))
        return {"text": result}, b""
    width, height = int(request["width"]), int(request["height"])

    if command == "ocr":
        visible, = _images(payload, width, height, 1)
        found = ocr_engine.recognize(visible)
        # Los párrafos unen los renglones de una frase: así se traduce mejor.
        paragraphs = [b.text for b in
                      image_translation.group_blocks(found["segments"])]
        return {"lines": _lines(found["segments"], found["words"]),
                "paragraphs": paragraphs}, b""

    if command == "censor":
        # Con la traducción a la vista llegan las dos imágenes: cada dato se
        # tapa en el sitio que ocupa en cada una.
        images = _images(payload, width, height, int(request.get("images", 1)))
        boxes = []
        for image in images:
            boxes += privacy.sensitive_boxes(ocr_engine.recognize(image)["segments"])
        return {"boxes": list(dict.fromkeys(boxes))}, b""

    if command == "translate":
        # `visible` lleva las censuras puestas: lo tapado ni se lee ni se envía.
        base, visible = _images(payload, width, height, 2)
        found = ocr_engine.recognize(visible)
        blocks = image_translation.group_blocks(found["segments"])
        if not blocks:
            raise RuntimeError("No se detectó texto")
        changed = image_translation.translate_blocks(
            blocks, request.get("target", "es"), bool(request.get("offline")))
        if not changed:
            raise RuntimeError("No hay nada que traducir a ese idioma")
        placed = ([], [])
        image = translate_render.render(base, changed, placed)
        areas = [QRectF(*block.box) for block in changed]

        def untouched(items):
            return [(t, b) for t, b in items
                    if not any(a.contains(QRectF(*b).center()) for a in areas)]

        lines = _lines(placed[0] + untouched(found["segments"]),
                       placed[1] + untouched(found["words"]))
        return {"lines": lines}, _rgba(image)

    raise ValueError(f"Orden desconocida: {command}")


def serve(source, sink):
    """Atiende peticiones hasta que se cierre la entrada."""
    while line := source.readline():
        payload = b""
        try:
            request = json.loads(line)
            size = int(request.get("bytes", 0))
            if not 0 <= size <= MAX_BYTES:
                return      # sin saber cuánto leer no se puede seguir
            payload = source.read(size)
            if len(payload) != size:
                return
            response, data = handle(request, payload)
            response["ok"] = True
        except Exception as exc:  # noqa: BLE001 - se muestra al usuario
            log.exception("Falló una petición")
            response, data = {"ok": False, "error": str(exc)}, b""
        response["bytes"] = len(data)
        sink.write(json.dumps(response).encode() + b"\n")
        sink.write(data)
        sink.flush()


def main():
    # La salida estándar es el canal: lo que impriman las librerías va a errores.
    sink = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    app = QGuiApplication.instance() or QGuiApplication([])  # fuentes para dibujar
    from utils.logs import setup_logging
    setup_logging()
    serve(sys.stdin.buffer, sink)
    del app


if __name__ == "__main__":
    main()
