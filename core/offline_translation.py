"""Traducción local inglés ⇄ español con OPUS-MT tc-big (CTranslate2).

Modelos de Helsinki-NLP (licencia CC-BY-4.0), convertidos a CTranslate2 int8.
Se descargan de una versión fija y se comprueba la huella de cada archivo.
"""

import hashlib
import importlib.util
import json
import logging
import os
import re
import shutil
import threading
import urllib.request
from collections import OrderedDict, deque

from core import stopping
from core.settings import data_dir

log = logging.getLogger(__name__)
_URL = "https://huggingface.co/CristianRojaas/{repo}/resolve/{revision}/{name}"
# idioma de destino -> (origen, repositorio, revisión, {archivo: sha256})
MODELS = {
    "es": ("en", "opus-mt-tc-big-en-es-ct2-int8",
           "e0286eb9e04e953265a7c1f45562f7ee8d77a18c", {
               "model.bin": "bd11ca371fb16da7e9a79602d472c16e339af94d8f71a9927a118a781726a11e",
               "config.json": "6bbca4937a83db5052caba2af3fe3ffbed7304c9e23c6b2bbf2dc360e937930f",
               "shared_vocabulary.json": "c7a6f1e3f43c2bff87035785f00792c3daeb079272263e4f5715b720c3269065",
               "source.spm": "b1763341d3a71262ed5aacc3f8287d3c3c2f2ae82295e11d03aea80879c98009",
               "target.spm": "c70086dcac73d9c759cca0b5f195a073033906dcd29433d6c5fe74e66b2cc8da"}),
    "en": ("es", "opus-mt-tc-big-es-en-ct2-int8",
           "ef46e61af1021c16b0d6808935b8fe76ef477a03", {
               "model.bin": "9e0c91c22413fa6189e0bbb2a19736e5f5d5d39c7d52268d588fb09a23aae66c",
               "config.json": "6bbca4937a83db5052caba2af3fe3ffbed7304c9e23c6b2bbf2dc360e937930f",
               "shared_vocabulary.json": "9079b872ce91bd50f78b7eca04e6fe72ff295a7ef2c726d177b43b23aeb6d126",
               "source.spm": "0a23783d3c79054e9033fa55aaaeeeb6513cf712063ea87b4eeff5014ee49134",
               "target.spm": "e8ba58a95c4029a5c5a16c43f6784ee30fe197a1766bf2dbacc9f9b255f9361e"}),
}
MODEL_MB = 235      # cada sentido
# En CPU Intel, CTranslate2 usa MKL y ocupa casi 1 GB más (2,3 frente a 1,4 GB
# de máximo en las mediciones) sin traducir más rápido; en AMD ya no lo usa.
# Se lee al cargar la librería, así que va antes de importarla.
os.environ.setdefault("CT2_USE_MKL", "0")
NAMES = {"es": "inglés → español", "en": "español → inglés"}
# Los modelos traducen frase a frase: varias juntas pueden perder alguna.
_SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZÁÉÍÓÚÑ¿¡\"'])")
# Para no "traducir" lo que ya está en el idioma de destino.
_WORDS = {
    "es": frozenset("el la los las un una de del que y en para por con se su tu es "
                    "está al lo más sin sobre como este esta".split()),
    "en": frozenset("the a an of to and in for is are with your you this that on "
                    "be it not from was were will can".split()),
}
_PATH = re.compile(r"^(?:[A-Za-z]:\\|\\\\|https?://|www\.|/\w)")
# Al vocabulario de en→es le faltan «Ú», «Í» y «Ó»: «Última» salía «ltima».
_STUBS = r"(ltim[oa]s?|nic[oa]s?|til(?:es)?|ndices?|tems?|ptim[oa]s?|rgan[oa]s?)\b"
_LOST_CAPITAL = re.compile(r"(^|[.!?¿¡:«\"(]\s*)" + _STUBS)
_STUB = re.compile(_STUBS)
_CAPITALS = {"l": "Ú", "n": "Ú", "t": "Ú", "p": "Ó", "r": "Ó"}
# Viñetas y numeración: el modelo las pierde; se apartan y se reponen.
_BULLET = re.compile(r"^((?:[•·▪●◦‣*–-]|\d{1,2}[.)])\s+)")
# Textos sueltos de interfaz que sin contexto salen mal (línea entera).
_GLOSSARY = {
    "es": {"learn more": "Más información", "out of stock": "Agotado"},
    "en": {"configuración": "Settings", "ajustes": "Settings"},
}
# Términos que se traducen literalmente: (está en el origen, lo que sale, lo correcto).
_TERMS = {"es": [("pull request", "solicitud de retiro", "pull request"),
                 ("pull request", "solicitud de extracción", "pull request")],
          "en": []}
# Varias frases a la vez con pocos hilos cada una: una pantalla llena tarda casi
# la mitad que de una en una con todos, y ocupa lo mismo. Con un solo hilo por
# frase, las sueltas irían más lentas (tools/translation_ajustes.py).
_LOGICAL = os.cpu_count() or 4
WORKERS = max(1, min(4, _LOGICAL * 3 // 4))
THREADS = max(min(2, _LOGICAL), _LOGICAL // 8)
BEAMS = 2           # con 4 tarda un 40 % más y no acierta más
BATCH = 8           # frases por trabajador
MEMORY = 4000       # frases que se recuerdan: los menús y botones se repiten
_memory = OrderedDict()     # (destino, frase) -> traducción
_loaded = {}
_lock = threading.Lock()


def folder(target):
    return data_dir() / "models" / f"opus_{MODELS[target][0]}_{target}"


def supported():
    return all(importlib.util.find_spec(n) for n in ("ctranslate2", "sentencepiece"))


def installed(target):
    return (target in MODELS and supported()
            and all((folder(target) / name).is_file() for name in MODELS[target][3]))


def download(target, progress=None):
    """Descarga e instala un sentido. Llamar fuera del hilo de la interfaz."""
    _source, repo, revision, files = MODELS[target]
    destination = folder(target)
    temp = destination.with_name(destination.name + ".tmp")
    shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir(parents=True)
    done = 0
    try:
        for name, expected in files.items():
            request = urllib.request.Request(
                _URL.format(repo=repo, revision=revision, name=name),
                headers={"User-Agent": "QuickSnap"})
            digest = hashlib.sha256()
            with urllib.request.urlopen(request, timeout=60) as response, \
                    (temp / name).open("wb") as out:
                while block := response.read(1 << 20):
                    out.write(block)
                    digest.update(block)
                    done += len(block)
                    if progress:
                        progress(min(99, done * 100 // (MODEL_MB * 1024 * 1024)))
            if digest.hexdigest() != expected:
                raise RuntimeError("El archivo descargado no es el esperado.")
        shutil.rmtree(destination, ignore_errors=True)
        temp.rename(destination)
    except OSError as exc:
        raise RuntimeError("No se pudo descargar el modelo de traducción.") from exc
    finally:
        shutil.rmtree(temp, ignore_errors=True)


def _load(target):
    if target not in _loaded:
        import ctranslate2
        import sentencepiece
        path = folder(target)
        json.loads((path / "config.json").read_text(encoding="utf-8"))
        _loaded[target] = (
            ctranslate2.Translator(str(path), compute_type="int8",
                                   inter_threads=WORKERS, intra_threads=THREADS),
            sentencepiece.SentencePieceProcessor(model_file=str(path / "source.spm")),
            sentencepiece.SentencePieceProcessor(model_file=str(path / "target.spm")))
    return _loaded[target]


def language_of(line):
    """"es", "en" o "" si la línea no da pistas suficientes."""
    words = re.findall(r"[^\W\d_]+", line.lower())
    spanish = sum(w in _WORDS["es"] for w in words) + len(re.findall("[áéíóúñ¿¡]", line.lower()))
    english = sum(w in _WORDS["en"] for w in words)
    if spanish == english:
        return ""
    return "es" if spanish > english else "en"


def _pending(lines, target):
    """Qué líneas hay que pasar por el modelo."""
    guesses = [language_of(line) for line in lines]
    source = MODELS[target][0]
    # Las líneas sin pistas siguen a la mayoría del texto.
    mostly_done = guesses.count(target) > guesses.count(source)
    return [bool(re.search(r"[^\W\d_]", line)) and not _PATH.match(line)
            and guess != target and not (mostly_done and not guess)
            for line, guess in zip(lines, guesses)]


def _restore_capitals(text):
    def capital(match):
        word = match.group(2)
        letter = "Í" if word.startswith(("ndice", "tem")) else _CAPITALS[word[0]]
        return match.group(1) + letter + word
    return _LOST_CAPITAL.sub(capital, text)


def _unexplained(tokens):
    """¿Hay una ficha desconocida que no sea una de esas mayúsculas?"""
    return any(token == "<unk>" and not _STUB.match("".join(tokens[i + 1:i + 2]).lstrip("▁"))
               for i, token in enumerate(tokens))


def _decode(translator, sentences, copy):
    """Las fichas de cada frase, repartidas entre los trabajadores."""
    found = [None] * len(sentences)
    # Las parecidas de largo van juntas, y las largas primero.
    order = sorted(range(len(sentences)), key=lambda i: -len(sentences[i]))
    size = min(BATCH, -(-len(order) // WORKERS))
    running = deque()

    def collect():
        group, results = running.popleft()
        for i, result in zip(group, results):
            found[i] = result.result().hypotheses[0]

    for start in range(0, len(order), size or 1):
        stopping.check()
        if len(running) > WORKERS:      # lo ya encargado no se puede cortar
            collect()
        group = order[start:start + size]
        running.append((group, translator.translate_batch(
            [sentences[i] for i in group], beam_size=BEAMS, replace_unknowns=copy,
            asynchronous=True)))
    while running:
        stopping.check()
        collect()
    return found


def _run(translator, batch):
    """Las fichas traducidas de cada frase.

    Copiar del original lo desconocido pone la palabra inglesa delante de
    «ndice»: solo se hace cuando no es una mayúscula que se sabe reponer.
    """
    found = _decode(translator, batch, False)
    again = [i for i, tokens in enumerate(found) if _unexplained(tokens)]
    for i, tokens in zip(again, _decode(translator, [batch[i] for i in again], True)):
        found[i] = tokens
    return [[t for t in tokens if t != "<unk>"] for tokens in found]


def _sentences(sentences, target):
    """{frase: traducción}, sin repetir trabajo dentro del texto ni entre capturas."""
    with _lock:
        translator, source, output = _load(target)
        new = [s for s in dict.fromkeys(sentences) if (target, s) not in _memory]
        batch = [source.encode(s, out_type=str) + ["</s>"] for s in new]
        for sentence, tokens in zip(new, _run(translator, batch)):
            _memory[target, sentence] = output.decode(tokens)
        found = {s: _memory[target, s] for s in sentences}
        for sentence in found:
            _memory.move_to_end((target, sentence))
        while len(_memory) > MEMORY:
            _memory.popitem(last=False)
    return found


def warm(target):
    """Va cargando el modelo mientras se lee la imagen. Los fallos salen al traducir."""
    try:
        with _lock:
            _load(target)
    except Exception:  # noqa: BLE001
        log.info("Precarga del traductor", exc_info=True)


def _finish(source, result, target):
    """Arreglos sobre lo que devuelve el modelo."""
    if target == "es":
        result = _restore_capitals(result)
    for term, wrong, right in _TERMS[target]:
        if term in source.lower():
            result = result.replace(wrong, right)
    return result


def translate(text, target="es"):
    """Traduce conservando las líneas; el origen es el idioma contrario."""
    original = [line.strip() for line in text.split("\n")]
    pending = _pending(original, target)
    if not any(pending):
        return text
    bullets = [_BULLET.match(line) for line in original]
    bare = [line[m.end():] if m else line for line, m in zip(original, bullets)]
    glossary = _GLOSSARY[target]
    known = [glossary.get(line.lower()) if wanted else None
             for line, wanted in zip(bare, pending)]
    # En mayúsculas el modelo se equivoca: se traduce en minúsculas.
    shouting = [line.isupper() and sum(c.isalpha() for c in line) > 3
                for line in bare]
    lines = [_SENTENCE.split(line.capitalize() if loud else line)
             if wanted and not fixed else []
             for line, wanted, loud, fixed in zip(bare, pending, shouting, known)]
    translated = _sentences([s for each in lines for s in each], target) if any(lines) else {}
    done = []
    for line, mark, sentences, loud, fixed in zip(original, bullets, lines, shouting, known):
        if fixed:
            result = fixed
        elif sentences:
            result = _finish(line, " ".join(translated[s] for s in sentences), target)
        else:
            done.append(line)
            continue
        result = result.upper() if loud else result
        done.append((mark.group(1) if mark else "") + result)
    return "\n".join(done)
