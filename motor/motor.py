"""Motor de texto para la interfaz web: OCR y traducción sobre la imagen.

Habla por la entrada y salida estándar. Cada petición es una línea JSON seguida
de `bytes` bytes (imágenes RGBA); cada respuesta, igual.
"""

import json
import logging
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from PyQt6.QtCore import QRectF  # noqa: E402
from PyQt6.QtGui import QGuiApplication  # noqa: E402

from core import (advanced_translation, azure, image_translation, ocr_engine,  # noqa: E402
                  offline_translation, privacy, translator)
from ui import translate_render  # noqa: E402
from ui.text_layer import TextLayer  # noqa: E402

log = logging.getLogger("motor")
MAX_BYTES = 512 * 1024 * 1024
AUTO_SECONDS = 12       # más que esto, en automático se usa algo más rápido
SMALL = 1_000_000       # píxeles: una captura así no suele llevar mucho texto
# La descarga va en su propio hilo: el canal sigue atendiendo y se consulta aparte.
_download = {"target": None, "percent": 0, "error": ""}


def _fetch(target):
    try:
        def progress(percent):
            _download.update(percent=percent)

        if target == "advanced":
            advanced_translation.download(progress)
            _download.update(percent=100)       # ahora se mide en este equipo
            advanced_translation.prepare()
        else:
            offline_translation.download(target, progress)
    except Exception as exc:  # noqa: BLE001 - se muestra al usuario
        log.exception("No se pudo descargar el modelo")
        _download["error"] = str(exc)
    finally:
        _download["target"] = None


def _status():
    return {"supported": offline_translation.supported(),
            "installed": {t: offline_translation.installed(t)
                          for t in offline_translation.MODELS},
            "size": offline_translation.MODEL_MB,
            "advanced": advanced_translation.status(), **_download}


def _start_download(target):
    if target != "advanced" and target not in offline_translation.MODELS:
        raise ValueError("Solo hay modelos para inglés y español")
    if target == "advanced" and not advanced_translation.supported():
        raise ValueError("La traducción avanzada necesita Windows de 64 bits")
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


def _read(image, cloud, notices):
    """Con Azure si está encendido; si no puede, con el lector del equipo."""
    if cloud.get("read"):
        try:
            return azure.read(image, cloud["read"])
        except azure.AzureError as exc:
            log.warning("Lectura con Azure: %s", exc)
            notices.append(f"Azure no leyó ({exc}); se leyó en tu equipo")
    return ocr_engine.recognize(image)


class Progress:
    """Manda a la app lo ya traducido: solo el trozo de imagen que cambia."""

    EVERY = 1.0             # segundos entre envíos: dibujar también cuesta

    def __init__(self, base, send):
        self.base, self.send = base, send
        self.shown, self.last = base, 0.0

    def __call__(self, blocks, done, total):
        # El último no hace falta: justo después va el resultado entero.
        if done >= total or not blocks or time.monotonic() - self.last < self.EVERY:
            return
        image = translate_render.render(self.base, blocks)
        ys, xs = np.nonzero((image != self.shown).any(axis=2))
        if not ys.size:
            return
        x, y, right, bottom = map(int, (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
        self.send({"partial": True, "ok": True, "done": done, "total": total, "x": x, "y": y,
                   "width": right - x, "height": bottom - y}, _rgba(image[y:bottom, x:right]))
        self.shown, self.last = image, time.monotonic()


def _quicker(texts, target, offline):
    """Modo automático: qué usar si la avanzada tardaría demasiado, o None.

    Devuelve (sin internet, aviso) para el traductor de siempre.
    """
    if advanced_translation.estimate(texts, target) <= AUTO_SECONDS:
        return None
    # Mejor la rápida de este equipo, si sabe estos idiomas; si no, la de línea.
    if (target in offline_translation.MODELS and offline_translation.installed(target)
            and all(advanced_translation.language_of(text) in ("es", "en", "")
                    and not translator.foreign(text) for text in texts)):
        return True, "Mucho texto: se usó la rápida"
    return None if offline else (False, "Mucho texto: se usó la traducción en línea")


def _advanced(texts, target, offline, notices, advance=None):
    """Con Hy-MT3; lo que no pueda, con el traductor de siempre."""
    results = [None] * len(texts)
    # De español a inglés, OPUS-MT acierta más y es inmediato.
    quick = target == "en" and offline_translation.installed("en")
    for i, text in enumerate(texts):
        if quick and advanced_translation.language_of(text) == "es":
            results[i] = offline_translation.translate(text, "en")
            if advance:
                advance(i, results[i])
    rest = [i for i, result in enumerate(results) if result is None]
    if rest:
        for i, result in zip(rest, advanced_translation.translate(
                [texts[i] for i in rest], target,
                advance=advance and (
                    lambda i, result, more: result and advance(rest[i], result, more)))):
            results[i] = result
    lost = [i for i, result in enumerate(results) if result is None]
    if lost:
        what = "1 párrafo" if len(lost) == 1 else f"{len(lost)} párrafos"
        try:
            found = image_translation.translate_texts([texts[i] for i in lost], target, offline, notices)
            notices.append(f"{what} con el traductor de siempre")
        except RuntimeError as exc:
            if len(lost) == len(texts):
                raise
            found = [texts[i] for i in lost]
            notices.append(f"Sin traducir {what}: {exc}")
        for i, result in zip(lost, found):
            results[i] = result
    return results


def _translate(blocks, target, offline, cloud, notices, advanced=False, progress=None):
    if cloud.get("translate"):
        try:
            return image_translation.translate_blocks(
                blocks, target, offline,
                lambda texts, _: azure.translate(texts, target, cloud["translate"]))
        except azure.AzureError as exc:
            log.warning("Traducción con Azure: %s", exc)
            notices.append(f"Azure no tradujo ({exc}); se tradujo sin él")
    if advanced == "auto":
        texts = [b.text for b in blocks if image_translation.translatable(b.text)]
        if quicker := _quicker(texts, target, offline):
            local, note = quicker
            try:
                changed = image_translation.translate_blocks(
                    blocks, target, local, notices=notices, progress=progress)
                notices.append(note)
                return changed
            except RuntimeError as exc:     # p. ej. no hay conexión
                log.info("Automático, sigue con la avanzada: %s", exc)
    if advanced:
        try:
            return image_translation.translate_blocks(
                blocks, target, offline,
                lambda texts, advance: _advanced(texts, target, offline, notices, advance),
                progress=progress)
        except (RuntimeError, OSError) as exc:
            log.warning("Traducción avanzada: %s", exc)
            notices.append(f"No se usó la traducción avanzada: {exc}")
    return image_translation.translate_blocks(
        blocks, target, offline, notices=notices, progress=progress)


def handle(request, payload, send=None):
    """Devuelve (respuesta, bytes). La primera imagen es la que se puede leer.

    Con `send(mensaje, bytes)` se van mandando los avances de una traducción.
    """
    command = request.get("cmd")
    if command == "ping":
        return {}, b""
    if command in ("status", "download"):
        if command == "download":
            _start_download(request.get("target"))
        return _status(), b""
    if command == "remove":
        if _download["target"] == "advanced":
            raise RuntimeError("Espera a que termine la descarga")
        advanced_translation.remove()
        return _status(), b""
    offline = bool(request.get("offline"))
    # «Sin internet» manda: ni traducir ni leer fuera.
    cloud = {} if offline and command != "azure_test" else request.get("azure") or {}
    if command == "azure_test":
        service = request.get("service")
        if service not in cloud:
            raise RuntimeError("Primero guarda la clave y enciéndelo")
        if service == "translate":
            azure.translate(["Hello"], "es", cloud["translate"])
        else:
            azure.read(np.full((64, 256, 3), 255, np.uint8), cloud["read"])
        return {}, b""
    width, height = int(request["width"]), int(request["height"])
    notices = []

    if command == "ocr":
        visible, = _images(payload, width, height, 1)
        found = _read(visible, cloud, notices)
        return {"lines": _lines(found["segments"], found["words"]),
                "notice": " · ".join(notices)}, b""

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
        advanced = advanced_translation.installed() and request.get("advanced")
        # En automático, una captura grande puede acabar sin usarla: no se abre aún.
        likely = advanced == "auto" and width * height <= SMALL or advanced and advanced != "auto"
        if likely and not cloud.get("translate"):
            threading.Thread(target=advanced_translation.warm, daemon=True).start()
        found = _read(visible, cloud, notices)
        blocks = image_translation.group_blocks(found["segments"])
        if not blocks:
            raise RuntimeError("No se detectó texto")
        changed = _translate(blocks, request.get("target", "es"), offline, cloud, notices,
                             advanced, Progress(base, send) if send and request.get("progress") else None)
        if not changed:
            raise RuntimeError(" · ".join(notices) or "No hay nada que traducir a ese idioma")
        placed = ([], [])
        image = translate_render.render(base, changed, placed)
        areas = [QRectF(*block.box) for block in changed]

        def untouched(items):
            return [(t, b) for t, b in items
                    if not any(a.contains(QRectF(*b).center()) for a in areas)]

        lines = _lines(placed[0] + untouched(found["segments"]),
                       placed[1] + untouched(found["words"]))
        # Para ver sobre la imagen qué decía cada párrafo traducido.
        originals = [dict(zip(("x", "y", "width", "height"), map(int, b.box)),
                          original=b.text) for b in changed]
        return {"lines": lines, "blocks": originals,
                "notice": " · ".join(notices)}, _rgba(image)

    raise ValueError(f"Orden desconocida: {command}")


def serve(source, sink):
    """Atiende peticiones hasta que se cierre la entrada."""
    def send(response, data):
        response["bytes"] = len(data)
        sink.write(json.dumps(response).encode() + b"\n")
        sink.write(data)
        sink.flush()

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
            response, data = handle(request, payload, send)
            response["ok"] = True
        except Exception as exc:  # noqa: BLE001 - se muestra al usuario
            log.exception("Falló una petición")
            response, data = {"ok": False, "error": str(exc)}, b""
        send(response, data)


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
