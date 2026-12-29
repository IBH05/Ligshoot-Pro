"""Acciones con OCR sobre un lienzo: traducir en la imagen y censurar datos.

Las usan la captura y el editor. `notify(mensaje, error=False, duration=...)`.
"""

import numpy as np
from PyQt6.QtCore import QRectF

from core import image_translation, ocr_engine, privacy
from ui import tasks, translate_render
from ui.commands import AddItem, ReplaceBase
from ui.items import Annotation
from ui.styles import style_for
from ui.text_layer import TextLayer


def _run(canvas, notify, message, work, done):
    if getattr(canvas, "busy", False):
        return
    canvas.busy = True
    notify(message, duration=60_000)
    version = canvas.base_version

    def finished(result, error):
        canvas.busy = False
        if error:
            notify(error, error=True)
        elif version != canvas.base_version:
            notify("La imagen cambió; vuelve a intentarlo", error=True)
        else:
            done(result)

    tasks.run(canvas, work, finished)


def _ocr(settings, image):
    return ocr_engine.recognize(
        image, settings.get("ocr_language"), engine=settings.get("ocr_engine"))


def read_text(canvas, settings, notify, changed=lambda: None):
    """Reconoce el texto de la imagen para poder seleccionarlo encima."""
    if canvas.reading or canvas.busy:
        return
    canvas.reading = True
    base, visible = canvas.base, canvas.censored_image()
    version = canvas.base_version
    notify("Leyendo el texto…", duration=60_000)

    def finished(result, error):
        canvas.reading = False
        if error:
            notify(error, error=True)
        elif version != canvas.base_version:
            if canvas.tool == "textsel" and not canvas.has_text():
                read_text(canvas, settings, notify, changed)
        else:
            layer = TextLayer(result["segments"], result["words"])
            canvas.remember_text(base, layer)
            notify("Arrastra sobre el texto para seleccionarlo" if layer.lines
                   else "No se detectó texto")
            changed()

    tasks.run(canvas, lambda: _ocr(settings, visible), finished)


def is_translated(canvas):
    pair = getattr(canvas, "translation", None)
    return pair is not None and np.array_equal(canvas.base, pair[2])


def toggle_translation(canvas, settings, notify, changed=lambda: None):
    """Traduce sobre la imagen o vuelve al original."""
    target = settings.get("translate_to")
    pair = getattr(canvas, "translation", None)
    if is_translated(canvas):
        canvas.undo_stack.push(ReplaceBase(canvas, pair[1], text="Ver original"))
        notify("Texto original")
        changed()
        return
    if pair and pair[0] == target and np.array_equal(canvas.base, pair[1]):
        canvas.undo_stack.push(ReplaceBase(canvas, pair[2], text="Traducir"))
        notify("Traducción")
        changed()
        return

    base, visible = canvas.base.copy(), canvas.censored_image()
    offline = settings.get("translate_offline")

    def work():
        found = _ocr(settings, visible)
        blocks = image_translation.group_blocks(found["segments"])
        if not blocks:
            return None
        notices = []
        translated = image_translation.translate_blocks(blocks, target, offline,
                                                        notices=notices)
        return found, translated, notices

    def done(result):
        if result is None:
            notify("No se detectó texto")
            return
        found, blocks, notices = result
        if not blocks:
            notify(" · ".join(notices) or "No hay nada que traducir a ese idioma")
            return
        placed = ([], [])
        translated = translate_render.render(base, blocks, placed)
        areas = [QRectF(*block.box) for block in blocks]

        def untouched(items):
            return [(t, b) for t, b in items
                    if not any(a.contains(QRectF(*b).center()) for a in areas)]

        canvas.remember_text(base, TextLayer(found["segments"], found["words"]))
        canvas.remember_text(translated, TextLayer(
            placed[0] + untouched(found["segments"]),
            placed[1] + untouched(found["words"])))
        canvas.translation = (target, base, translated)
        canvas.undo_stack.push(ReplaceBase(canvas, translated, text="Traducir"))
        canvas.set_tool("textsel")          # la traducción queda seleccionable
        notify(" · ".join(["Traducido · arrastra para seleccionar", *notices]))
        changed()

    _run(canvas, notify, "Traduciendo…", work, done)


def censor_sensitive(canvas, settings, notify, changed=lambda: None):
    """Tapa con bloques lo que parezca un dato sensible."""
    visible = canvas.censored_image()

    def done(found):
        boxes = privacy.sensitive_boxes(found["segments"])
        if not boxes:
            notify("No se detectaron datos sensibles; revísalo igualmente")
            return
        style = style_for(settings, "redact")
        canvas.commit_text()
        canvas.undo_stack.beginMacro("Censurar datos")
        for x, y, w, h in boxes:
            data = {**style, "points": [(x - 3, y - 2), (x + w + 3, y + h + 2)]}
            item = Annotation("redact", data, canvas.source)
            canvas.undo_stack.push(AddItem(canvas, item, "Censurar"))
        canvas.undo_stack.endMacro()
        zones = "1 zona censurada" if len(boxes) == 1 else f"{len(boxes)} zonas censuradas"
        notify(f"{zones} · comprueba que no falte nada")
        changed()

    _run(canvas, notify, "Buscando datos sensibles…",
         lambda: _ocr(settings, visible), done)
