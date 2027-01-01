"""Traducir sobre la imagen: qué bloques de texto hay, sus colores y cómo borrarlos.

El dibujo del texto traducido está en ui/translate_render.py.
"""

import re
from dataclasses import dataclass, field

import cv2
import numpy as np

from core import offline_translation, stopping, translator

_LITERAL = re.compile(r"https?://\S+|www\.\S+|[A-Za-z]:\\\S*|[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


@dataclass
class Block:
    """Un párrafo: sus líneas (cajas x, y, w, h) y su traducción."""

    lines: list                              # [(texto, caja)]
    translation: str = ""
    colors: list = field(default_factory=list)   # [(fondo, texto, liso)] en BGR
    ink: list = field(default_factory=list)      # [(x, y, w, h, píxeles)] por línea

    @property
    def text(self):
        return " ".join(t for t, _ in self.lines)

    @property
    def box(self):
        left = min(b[0] for _, b in self.lines)
        top = min(b[1] for _, b in self.lines)
        right = max(b[0] + b[2] for _, b in self.lines)
        bottom = max(b[1] + b[3] for _, b in self.lines)
        return left, top, right - left, bottom - top


def _continues(previous, line):
    """¿`line` es el mismo párrafo que `previous`? Ante la duda, no."""
    text, (x, y, w, h) = previous
    following, (nx, ny, nw, nh) = line
    if not 0.75 < nh / h < 1.33:
        return False
    # La altura de la caja no basta para separar un título de su texto: el
    # ancho medio por letra sí delata otro tamaño.
    if min(len(text), len(following)) >= 8 and not (
            0.7 < (nw / len(following)) / (w / len(text)) < 1.4):
        return False
    if not -0.4 * h <= ny - (y + h) <= 0.6 * h:
        return False
    aligned = abs(nx - x) < 1.2 * h or abs((nx + nw / 2) - (x + w / 2)) < h
    # Las líneas cortas o que acaban en punto suelen ser elementos de una lista.
    return aligned and w > 8 * h and not text.rstrip().endswith((".", ":", "!", "?"))


def group_blocks(segments):
    blocks = []
    for segment in sorted(segments, key=lambda s: (s[1][1], s[1][0])):
        for block in reversed(blocks):
            if _continues(block.lines[-1], segment):
                block.lines.append(segment)
                break
        else:
            blocks.append(Block([segment]))
    return blocks


def translatable(text):
    return any(c.isalpha() for c in _LITERAL.sub("", text))


def keep_literals(original, translated):
    """Correos y enlaces vuelven tal cual, aunque el traductor los cambie."""
    literals = iter(_LITERAL.findall(original))
    return _LITERAL.sub(lambda m: next(literals, m.group()), translated)


def _restore_damaged(original, translated):
    """Un literal al que le falta la @ o le sobran espacios vuelve a su forma."""
    for literal in _LITERAL.findall(original):
        letters = [c for c in literal if c.isalnum()]
        if literal not in translated and letters:
            damaged = r"[\W_]{0,3}".join(map(re.escape, letters))
            translated = re.sub(damaged, lambda _: literal, translated, count=1)
    return translated


def _around_literals(text, target, offline):
    """Traduce lo que rodea a correos y enlaces, sin que el traductor los vea."""
    pieces = [translator.translate(p.strip(), target, offline).strip()
              if any(c.isalpha() for c in p) else p.strip()
              for p in _LITERAL.split(text)]
    literals = _LITERAL.findall(text) + [""]
    return " ".join(part for pair in zip(pieces, literals) for part in pair if part)


def _parts(texts, indexes, least=8, letters=1200):
    """Tandas para enseñar lo que ya esté: pocos párrafos largos o muchos cortos."""
    part, size = [], 0
    for i in indexes:
        part.append(i)
        size += len(texts[i])
        if len(part) >= least and size >= letters:
            yield part
            part, size = [], 0
    if part:
        yield part


def translate_texts(texts, target, offline, notices, advance=None):
    """Traduce juntos solo los textos que parecen del mismo idioma.

    El servicio detecta un idioma por petición: con ruso e inglés mezclados
    dejaba uno sin traducir. Lo que está en otro alfabeto y no se puede
    traducir (sin internet) se deja como está y se dice en `notices`.
    """
    groups = {}
    in_parts = offline and advance
    for i, text in enumerate(texts):
        key = (translator.foreign(text), offline_translation.language_of(text))
        groups.setdefault(key, []).append(i)
    results = list(texts)
    done, skipped, problem = 0, 0, None
    batches = [(foreign, part) for (foreign, _), indexes in groups.items()
               for part in (_parts(texts, indexes) if in_parts else [indexes])]
    for foreign, indexes in batches:
        stopping.check()
        batch = [texts[i] for i in indexes]
        try:
            found = translator.translate("\n".join(batch), target, offline).split("\n")
            if len(found) != len(batch):    # el servicio unió o partió líneas
                found = [translator.translate(t, target, offline) for t in batch]
        except RuntimeError as exc:
            if not foreign:
                raise
            skipped, problem = skipped + len(batch), exc
            continue
        done += 1
        for i, result in zip(indexes, found):
            results[i] = result
            if advance:
                advance(i, result, i != indexes[-1])
    if problem:
        if not done:
            raise problem
        if notices is not None:
            what = "1 párrafo" if skipped == 1 else f"{skipped} párrafos"
            notices.append(f"Sin traducir {what}: {problem}")
    return results


def _changes(block, result):
    """Apunta la traducción; False si dice lo mismo que el original."""
    result = result.strip()
    if not result or result.casefold() == block.text.strip().casefold():
        return False
    block.translation = result
    return True


def translate_blocks(blocks, target, offline=False, provider=None, notices=None,
                     progress=None, draft=()):
    """Rellena `translation` y devuelve solo los bloques que cambian.

    `provider(textos, avisar) -> lista` sustituye al traductor de siempre.
    `progress(bloques listos, hechos, total)` se llama según van llegando.
    En `notices` se apunta lo que haya quedado sin traducir.
    `draft`: los bloques que ya traían una traducción, que aquí se mejora; en
    los avances siguen con ella hasta que llega la suya.
    """
    wanted = [b for b in blocks if translatable(b.text)]
    if not wanted:
        return []
    texts = [b.text for b in wanted]
    drafted = {id(block) for block in draft}
    seen, ready = set(), {i: b for i, b in enumerate(wanted) if id(b) in drafted}

    def advance(index, result, more=False):
        """`more`: vienen otros enseguida; se enseñan todos juntos."""
        if index in seen:
            return
        seen.add(index)
        block = wanted[index]
        if result and _changes(block, _restore_damaged(
                block.text, keep_literals(block.text, result))):
            ready[index] = block
        else:
            ready.pop(index, None)
        if not more:
            progress(list(ready.values()), len(seen), len(wanted))

    advance = advance if progress else None
    results = (provider(texts, advance) if provider
               else translate_texts(texts, target, offline, notices, advance))
    changed = []
    for block, result in zip(wanted, results):
        result = _restore_damaged(block.text, keep_literals(block.text, result))
        if not provider and any(x not in result for x in _LITERAL.findall(block.text)):
            result = _around_literals(block.text, target, offline)
        if _changes(block, result):
            changed.append(block)
    return changed


def _padded(image, box):
    x, y, w, h = box
    pad = max(2, int(h * 0.12))
    height, width = image.shape[:2]
    return (max(0, int(x) - pad), max(0, int(y) - pad),
            min(width, int(x + w + 0.5) + pad), min(height, int(y + h + 0.5) + pad))


def sample_colors(image, box):
    """(color de fondo, color del texto, fondo liso) de una línea."""
    x1, y1, x2, y2 = _padded(image, box)
    region = image[y1:y2, x1:x2].astype(np.int16)
    ring = np.concatenate([region[:2].reshape(-1, 3), region[-2:].reshape(-1, 3),
                           region[:, :2].reshape(-1, 3),
                           region[:, -2:].reshape(-1, 3)])
    background = np.median(ring, axis=0)
    # Estricto: un relleno plano sobre un degradado dejaría un parche visible.
    flat = np.percentile(np.abs(ring - background).max(axis=1), 90) < 8
    distance = np.abs(region - background).max(axis=2)
    peak = np.percentile(distance, 99)
    if peak >= 30:
        foreground = np.median(region[distance >= 0.7 * peak], axis=0)
    else:
        foreground = np.full(3, 0 if background.mean() > 128 else 255)
    return (tuple(int(v) for v in background),
            tuple(int(v) for v in foreground), bool(flat))


def measure_ink(image, box, background):
    """(x, y, ancho, alto, píxeles) de los trazos: da tamaño, sitio y grosor."""
    x1, y1, x2, y2 = _padded(image, box)
    distance = np.abs(image[y1:y2, x1:x2].astype(np.int16) - background).max(axis=2)
    peak = np.percentile(distance, 99)
    mask = distance >= max(30, 0.5 * peak)
    ys, xs = np.nonzero(mask)
    if not ys.size:
        x, y, w, h = box
        return int(x), int(y), int(w), int(h), 0
    return (x1 + int(xs.min()), y1 + int(ys.min()), int(np.ptp(xs)) + 1,
            int(np.ptp(ys)) + 1, int(mask.sum()))


def erase(image, blocks):
    """Copia de la imagen sin el texto de los bloques; anota sus colores."""
    for block in blocks:
        block.colors = [sample_colors(image, box) for _, box in block.lines]
        block.ink = [measure_ink(image, box, color[0])
                     for (_, box), color in zip(block.lines, block.colors)]
    result = image.copy()
    mask = np.zeros(image.shape[:2], np.uint8)
    for block in blocks:
        for (_, box), (background, _, flat) in zip(block.lines, block.colors):
            x1, y1, x2, y2 = _padded(image, box)
            if flat:
                result[y1:y2, x1:x2] = background
            else:           # fondo con textura: rellenar solo los trazos
                region = image[y1:y2, x1:x2].astype(np.int16)
                strokes = np.abs(region - background).max(axis=2) > 40
                mask[y1:y2, x1:x2][strokes] = 255
    if mask.any():
        mask = cv2.dilate(mask, np.ones((3, 3), np.uint8))
        result = cv2.inpaint(result, mask, 3, cv2.INPAINT_TELEA)
    return result
