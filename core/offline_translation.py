"""Traducción rápida en este equipo, con los modelos de Firefox Translations.

Son de Mozilla (licencia MPL 2.0) y los hace funcionar `core/marian.py`. Cada
idioma se descarga aparte (unos 25 MB por sentido) y todos pasan por el inglés:
del francés al español se traduce dos veces. `core/models/idiomas.json` dice de
dónde sale cada archivo y qué huella tiene (tools/idiomas_catalogo.py).
"""

import hashlib
import importlib.util
import json
import logging
import re
import shutil
import threading
import urllib.request
import zlib
from collections import OrderedDict
from functools import lru_cache
from pathlib import Path

from core import language, vocabulary
from core.settings import data_dir

log = logging.getLogger(__name__)
CATALOG = Path(__file__).resolve().parent / "models" / "idiomas.json"
MEMORY = 4000       # frases que se recuerdan: los menús y botones se repiten
OPEN = 3            # modelos abiertos a la vez (unos 100 MB cada uno)
_PATH = re.compile(r"^(?:[A-Za-z]:\\|\\\\|https?://|www\.|/\w)")
# Viñetas y numeración: el modelo las pierde; se apartan y se reponen.
_BULLET = re.compile(r"^((?:[•·▪●◦‣*–-]|\d{1,2}[.)])\s+)")
# Los modelos traducen frase a frase: varias juntas pueden perder alguna.
_END = re.compile(r"[.!?…][\"'»”)]*\s+|[。！？]+\s*")
_SHORTENED = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Sr|Sra|Prof|St|No|vs|[A-ZÁÉÍÓÚ])|\b[ap]\. ?[ej])\.\s+$")
_memory = OrderedDict()     # (par, frase) -> traducción
_loaded = OrderedDict()     # par -> modelo abierto
_lock = threading.Lock()


class Missing(RuntimeError):
    """Sin internet no se puede: falta descargar algo o no hay modelo."""

    def __init__(self, languages):
        names = " y ".join(language.NAMES.get(code, code) for code in languages)
        super().__init__(f"Para traducir sin internet falta descargar: {names}." if names
                         else "Ese idioma solo se traduce con internet.")


@lru_cache(1)
def _catalog():
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def packs():
    """Los idiomas que se pueden descargar, con el español delante. Cada uno
    va y vuelve del inglés, menos el japonés y el chino, que solo van."""
    codes = {code for pair in _catalog()["pairs"] for code in pair.split("-")} - {"en"}
    return sorted(codes, key=lambda code: (code != "es", language.NAMES[code]))


def _pairs(code):
    return [pair for pair in (f"{code}-en", f"en-{code}") if pair in _catalog()["pairs"]]


def speaks(target):
    """¿Se puede traducir a ese idioma, aunque falte descargarlo?"""
    return target == "en" or f"en-{target}" in _catalog()["pairs"]


def size(code):
    """MB que se descargan para ese idioma."""
    return round(sum(file["size"] for pair in _pairs(code)
                     for file in _catalog()["pairs"][pair].values()) / 1e6)


def folder(pair):
    return data_dir() / "models" / "rapida" / pair


def supported():
    return all(importlib.util.find_spec(n) for n in ("openvino", "sentencepiece"))


def _ready(pair):
    return all((folder(pair) / kind).is_file() for kind in ("model", "vocab"))


def downloaded(code):
    """¿Está ese idioma entero?"""
    return supported() and bool(_pairs(code)) and all(map(_ready, _pairs(code)))


def installed(target):
    """¿Se puede traducir a ese idioma, al menos desde alguno?"""
    if target == "en":
        return any(map(downloaded, packs()))
    return speaks(target) and downloaded(target)


def route(source, target):
    """Los pares por los que hay que pasar."""
    if source == target:
        return []
    return [f"{source}-en"] * (source != "en") + [f"en-{target}"] * (target != "en")


def _lacking(source, target):
    return [code for code in dict.fromkeys((source, target))
            if code != "en" and not downloaded(code)]


def download(code, progress=None):
    """Descarga e instala un idioma. Llamar fuera del hilo de la interfaz."""
    wanted = [pair for pair in _pairs(code) if not _ready(pair)]
    total = sum(file["size"] for pair in wanted for file in _catalog()["pairs"][pair].values())
    done = 0

    def received(count):
        nonlocal done
        done += count
        if progress:
            progress(min(99, done * 100 // total))

    for pair in wanted:
        _download_pair(pair, received)
    # Los de versiones anteriores de la app (235 MB cada uno) ya no se usan.
    for old in (data_dir() / "models").glob("opus_*_*"):
        shutil.rmtree(old, ignore_errors=True)


def _download_pair(pair, received):
    destination = folder(pair)
    temp = destination.with_name(pair + ".tmp")
    shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir(parents=True)
    try:
        for kind, file in _catalog()["pairs"][pair].items():
            request = urllib.request.Request(f"{_catalog()['url']}/{file['path']}",
                                             headers={"User-Agent": "QuickSnap"})
            digest, unpack = hashlib.sha256(), zlib.decompressobj(31)
            with urllib.request.urlopen(request, timeout=60) as response, \
                    (temp / kind).open("wb") as out:
                while block := response.read(1 << 18):
                    data = unpack.decompress(block)
                    out.write(data)
                    digest.update(data)
                    received(len(block))
            if digest.hexdigest() != file["sha256"]:
                raise RuntimeError("El archivo descargado no es el esperado.")
        shutil.rmtree(destination, ignore_errors=True)
        temp.rename(destination)
    except zlib.error as exc:
        raise RuntimeError("El archivo descargado no es el esperado.") from exc
    except OSError as exc:
        raise RuntimeError("No se pudo descargar el modelo de traducción.") from exc
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def _load(pair):
    if pair not in _loaded:
        from core import marian
        _loaded[pair] = marian.Translator(folder(pair) / "model", folder(pair) / "vocab")
        while len(_loaded) > OPEN:
            _loaded.popitem(last=False)
    _loaded.move_to_end(pair)
    return _loaded[pair]


def warm(target):
    """Va abriendo el modelo mientras se lee la imagen. Los fallos salen al traducir."""
    try:
        # Al inglés se puede llegar desde varios: se abre si solo hay uno.
        known = [code for code in packs() if downloaded(code)] if target == "en" else []
        pair = f"en-{target}" if target != "en" else f"{known[0]}-en" if len(known) == 1 else None
        with _lock:
            if pair:
                _load(pair)
    except Exception:  # noqa: BLE001
        log.info("Precarga del traductor", exc_info=True)


def languages_of(texts, target="es"):
    """El idioma de cada texto de una captura, o "" si no se reconoce."""
    # Quien descarga un idioma lo usa: ante la duda, uno de esos. Y si pide el
    # inglés es que lo que tiene delante está en otro; lo normal, en español.
    known = [code for code in packs() if downloaded(code)]
    others = () if target != "en" else ("es",) if "es" in known else known
    found = language.guess(texts, {"en", target, *others}, known)
    return ["en" if vocabulary.label(text, "es") else "es" if vocabulary.label(text, "en") else code
            for text, code in zip(texts, found)]


def _foreign(text):
    return any(c >= "\u0370" and c.isalpha() for c in text)


def knows(texts, target):
    """¿Están descargados todos los idiomas que hacen falta para esto?"""
    return installed(target) and all(
        not _lacking(code, target) if code else not _foreign(text)
        for text, code in zip(texts, languages_of(texts, target)) if code != target)


def _split(text):
    """Las frases de un renglón."""
    found, start = [], 0
    for match in _END.finditer(text):
        after = text[match.end():match.end() + 1]
        if match.group()[0] in "。！？" or (
                (after.isupper() or after in ("¿", "¡", '"', "'", "«", "“"))
                and not _SHORTENED.search(text[start:match.end()])):
            found.append(text[start:match.end()].strip())
            start = match.end()
    return [part for part in (*found, text[start:].strip()) if part]


def _tidy(source, result):
    """Manías de los modelos con los textos sueltos."""
    for mark, opening in (("?？", "¿"), ("!！", "¡")):
        if not any(each in source for each in mark):
            result = result.replace(opening, "")
    if ":" not in source:       # de los títulos de Wikipedia con que aprendieron
        result = re.sub(r"^(?:Categoría|Category|Catégorie|Kategorie|Categoria): ?", "", result)
    first = source[:1]
    if first.islower() and result[:1].isupper() and not result[1:2].isupper():
        result = result[:1].lower() + result[1:]
    elif first.isupper() and result[:1].islower():
        result = result[:1].upper() + result[1:]
    return result.strip()


def _label(text, pair):
    """Los botones y menús conocidos no pasan por el modelo."""
    return vocabulary.label(text, pair[3:]) if pair in ("en-es", "es-en") else None


def _sentences(sentences, pair):
    """{frase: traducción}, sin repetir trabajo dentro del texto ni entre capturas."""
    source, target = pair.split("-")
    found = {}
    with _lock:
        for sentence in dict.fromkeys(sentences):
            found[sentence] = _label(sentence, pair) or _memory.get((pair, sentence))
        new = [sentence for sentence, known in found.items() if not known]
        if new:
            plain = [vocabulary.simplify(s, target) if source == "en" else s for s in new]
            for sentence, result in zip(new, _load(pair).translate(plain)):
                result = _tidy(sentence, result)
                if source == "en":
                    result = vocabulary.repair(sentence, result, target)
                found[sentence] = _memory[pair, sentence] = result or sentence
        for sentence in sentences:
            if (pair, sentence) in _memory:
                _memory.move_to_end((pair, sentence))
        while len(_memory) > MEMORY:
            _memory.popitem(last=False)
    return found


def _translate_lines(lines, source, target):
    """Los renglones de un idioma, ya sin viñetas."""
    # En mayúsculas el modelo se equivoca: se traduce en minúsculas.
    loud = [line.isupper() and sum(c.isalpha() for c in line) > 3 for line in lines]
    found = [line.capitalize() if shouting else line for line, shouting in zip(lines, loud)]
    for pair in route(source, target):
        parts = [[line] if _label(line, pair) else _split(line) for line in found]
        known = _sentences([part for each in parts for part in each], pair)
        found = [" ".join(known[part] for part in each) for each in parts]
    return [line.upper() if shouting else line for line, shouting in zip(found, loud)]


def translate(text, target="es", source=None):
    """Traduce conservando los renglones. Lo que ya está en ese idioma se deja.

    Sin `source`, el idioma de cada renglón se averigua. Si falta alguno por
    descargar se traduce el resto; si no queda nada que se pueda, `Missing`.
    """
    lines = [line.strip() for line in text.split("\n")]
    wanted = [bool(re.search(r"[^\W\d_]", line)) and not _PATH.match(line) for line in lines]
    guesses = [source] * len(lines) if source else languages_of(lines, target)
    if not speaks(target):
        raise Missing([])
    lacking, groups, stuck = [], {}, False
    for i, code in enumerate(guesses):
        if not wanted[i] or code == target:
            continue
        if not code:            # otro alfabeto, o unas letras que no dicen nada
            stuck = stuck or _foreign(lines[i])
        elif gap := _lacking(code, target):
            lacking += gap
        else:
            groups.setdefault(code, []).append(i)
    if not groups:
        if lacking or stuck:
            raise Missing(list(dict.fromkeys(lacking)))
        return text
    for code, places in groups.items():
        marks = [_BULLET.match(lines[i]) for i in places]
        bare = [lines[i][mark.end():] if mark else lines[i] for i, mark in zip(places, marks)]
        for i, mark, result in zip(places, marks, _translate_lines(bare, code, target)):
            lines[i] = (mark.group(1) if mark else "") + result
    return "\n".join(lines)
