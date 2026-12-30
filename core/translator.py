"""Traducción: Google en línea y, si falla, el modelo local (inglés ⇄ español)."""

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict

from config import TRANSLATION_MAX_CHUNK
from core import offline_translation

log = logging.getLogger(__name__)
# Los servicios habituales devuelven 429 a Python; este es el de la extensión
# de diccionario de Chrome. No es oficial: si cambia, queda el modelo local.
ENDPOINT = "https://clients5.google.com/translate_a/t"
RETRY_DELAYS = (1.0, 3.0)     # segundos antes de cada reintento
CACHE_SIZE = 200
_cache = OrderedDict()        # (idioma, fragmento) -> traducción


def chunk_text(text, max_size=TRANSLATION_MAX_CHUNK):
    """Parte por líneas; una línea demasiado larga se corta por tamaño."""
    chunks, current = [], ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > max_size and current:
            chunks.append(current)
            current = ""
        while len(line) > max_size:
            chunks.append(line[:max_size])
            line = line[max_size:]
        current += line
    if current:
        chunks.append(current)
    return chunks


def _fetch(text, target):
    """Una petición al servicio (no oficial) de Google Translate."""
    query = urllib.parse.urlencode(
        {"client": "dict-chrome-ex", "sl": "auto", "tl": target})
    request = urllib.request.Request(
        f"{ENDPOINT}?{query}", data=urllib.parse.urlencode({"q": text}).encode(),
        headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=10) as response:
        data = json.loads(response.read().decode("utf-8"))
    first = data[0]                 # [["traducción", "en"]] o ["traducción"]
    return first[0] if isinstance(first, list) else str(first)


def _online(text, target):
    for delay in (*RETRY_DELAYS, None):
        try:
            return _fetch(text, target)
        except (OSError, ValueError, TypeError, IndexError) as exc:
            limited = getattr(exc, "code", None) == 429
            if delay is None or limited:     # insistir no quita un bloqueo
                raise
            time.sleep(delay)


def foreign(text):
    """¿Está sobre todo en un alfabeto que no es el latino?"""
    letters = [c for c in text if c.isalpha()]
    return sum(c >= "\u0370" for c in letters) * 2 > len(letters)


def _local(text, target):
    """El modelo local solo sabe inglés y español: con ruso inventaría."""
    if foreign(text):
        raise RuntimeError(
            "Sin internet solo se traduce entre inglés y español; "
            "para este idioma hace falta conexión.")
    return offline_translation.translate(text, target)


def translate(text, target="es", offline=False):
    """Traduce conservando los saltos de línea. Lanza RuntimeError legible."""
    if not text.strip():
        return ""
    local = offline_translation.installed(target)
    if offline:
        if not local:
            raise RuntimeError(
                "Sin internet solo se traduce entre inglés y español: "
                "descarga el modelo en Ajustes.")
        return _local(text, target)

    parts = []
    try:
        for chunk in chunk_text(text):
            body = chunk.strip("\n")
            key = (target, body)
            result = _cache.get(key)
            if result is None:
                result = _online(body, target) if body.strip() else body
                if result:
                    _cache[key] = result
                    if len(_cache) > CACHE_SIZE:
                        _cache.popitem(last=False)
            parts.append(result + ("\n" if chunk.endswith("\n") else ""))
    except (OSError, ValueError, TypeError, IndexError) as exc:
        log.warning("Falló la traducción en línea: %s", exc)
        if local:
            return _local(text, target)
        raise RuntimeError(
            "No se pudo traducir en línea. Revisa la conexión o descarga el "
            "modelo sin internet en Ajustes.") from exc
    return "".join(parts)
