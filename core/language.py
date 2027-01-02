"""En qué idioma está cada texto de una captura, sin salir del equipo.

Las letras no latinas se reconocen solas. Las latinas, por trozos de una a cuatro
letras y palabras enteras, con pesos aprendidos de las traducciones de una
veintena de programas libres (tools/idiomas_detector.py). Un botón suelto no da
para saberlo, así que los textos de la captura se ayudan entre sí.
"""

import re
import zlib
from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL = Path(__file__).resolve().parent / "models" / "idiomas_latinos.npz"
NAMES = {"en": "inglés", "es": "español", "fr": "francés", "de": "alemán", "it": "italiano",
         "pt": "portugués", "ca": "catalán", "gl": "gallego", "eu": "euskera", "nl": "neerlandés",
         "pl": "polaco", "ro": "rumano", "sv": "sueco", "da": "danés", "no": "noruego",
         "fi": "finés", "cs": "checo", "hu": "húngaro", "tr": "turco", "ru": "ruso",
         "uk": "ucraniano", "ja": "japonés", "zh": "chino"}
BITS = 15
_WORDS = re.compile(r"[^\W\d_]+|[¿¡]")
_LITERAL = re.compile(r"https?://\S+|www\.\S+|[A-Za-z]:\\\S*|\S+@\S+|\S*[/\\_]\S*")
_CYRILLIC = re.compile("[\u0400-\u04ff]")
_KANA = re.compile("[\u3040-\u30ff]")
_HAN = re.compile("[\u3400-\u9fff]")
EXPECTED, POSSIBLE = 50.0, 8.0      # cuánto más se espera un idioma que otro cualquiera
CLEAR = np.log(0.6) # y la seguridad que se le pide a los demás
ROUNDS = 4          # vueltas para que los textos se pongan de acuerdo


def pieces(text):
    """Los trozos que se miran. Los mismos al aprender y al reconocer."""
    for word in _WORDS.findall(text.lower()):
        yield "=" + word
        word = f" {word} "
        for size in (1, 2, 3, 4):
            for i in range(len(word) - size + 1):
                yield word[i:i + size]


def features(text):
    """(columnas, valores) de un texto, o None si no tiene letras."""
    places = [zlib.crc32(piece.encode()) >> (32 - BITS) for piece in pieces(text)]
    if not places:
        return None
    columns, counts = np.unique(places, return_counts=True)
    values = np.sqrt(counts)
    return columns, values / np.linalg.norm(values)


@lru_cache(1)
def _model():
    with np.load(MODEL) as data:
        return [str(c) for c in data["languages"]], data["weights"], data["bias"], float(data["scale"])


@lru_cache(4096)
def _likely(text):
    """Logaritmo de lo probable que es cada idioma latino."""
    languages, weights, bias, scale = _model()
    found = features(text)
    if found is None:
        return None
    columns, values = found
    # De una palabra suelta hay que fiarse poco; de una frase, bastante.
    trust = min(2.5, 0.5 + sum(c.isalpha() for c in text) / 30)
    logits = trust * ((weights[:, columns] * values).sum(1) * scale + bias)
    return logits - np.logaddexp.reduce(logits)


def _other_script(text):
    """"ja", "zh", "ru", "uk" o "" por las letras; None si son latinas."""
    letters = sum(c.isalpha() for c in text)
    if 3 * (len(_KANA.findall(text)) + len(_HAN.findall(text))) > letters > 0:
        return "ja" if _KANA.search(text) else "zh"
    if 2 * len(_CYRILLIC.findall(text)) > letters:
        return "uk" if re.search("[іїєґІЇЄҐ]", text) else "ru"
    if 2 * sum(c >= "\u0370" for c in text if c.isalpha()) > letters:
        return ""
    return None


def guess(texts, expected=("en", "es"), possible=()):
    """El idioma de cada texto: "" si no tiene letras o no está claro.

    Ante la duda gana uno de los `expected` y, tras ellos, uno de los `possible`;
    cualquier otro tiene que verse claro.
    """
    bare = [_LITERAL.sub(" ", text) for text in texts]
    found = [_other_script(text) for text in bare]
    if "ja" in found:       # un título japonés puede no llevar más que ideogramas
        found = ["ja" if code == "zh" else code for code in found]
    if "uk" in found and found.count("uk") * 4 > found.count("ru"):
        found = ["uk" if code == "ru" else code for code in found]
    rows = {i: _likely(text) for i, text in enumerate(bare) if found[i] is None}
    rows = {i: row for i, row in rows.items() if row is not None}
    if rows:
        languages = _model()[0]
        start = np.array([EXPECTED if code in expected else POSSIBLE if code in possible else 1.0
                          for code in languages])
        table = np.stack(list(rows.values()))
        weight = np.sqrt([min(80, len(bare[i])) for i in rows])[:, None]
        mix = start = start / start.sum()
        for _ in range(ROUNDS):
            each = table + np.log(mix)
            each = weight * np.exp(each - np.logaddexp.reduce(each, axis=1, keepdims=True))
            mix = (each.sum(0) - each).clip(0) / 5 + start      # lo que dicen los demás textos
            mix /= mix.sum(1, keepdims=True)
        usual = np.array([code in (*expected, *possible) for code in languages])
        for i, row in zip(rows, table + np.log(mix)):
            best = int(row.argmax())
            if not usual[best] and row[best] - np.logaddexp.reduce(row) < CLEAR:
                best = int(np.where(usual, row, -np.inf).argmax()) if usual.any() else None
            found[i] = "" if best is None else languages[best]
    return [code or "" for code in found]
