"""Genera core/models/idiomas_latinos.npz: reconocer el idioma de un texto.

    pip install scikit-learn
    python tools/idiomas_detector.py            # aprende y mide
    python tools/idiomas_detector.py medir      # solo mide

Aprende de los textos traducidos de varias librerías de Python con licencias
permisivas (BSD, MIT y Apache), que se bajan de PyPI. Lo que se usa para medir
(JupyterLab y django-allauth) no interviene en el aprendizaje.
"""

import collections
import gettext
import io
import random
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import language  # noqa: E402

LANGUAGES = "en es fr de it pt ca gl eu nl pl ro sv da no fi cs hu tr".split()
LEARN = ("django==6.1.4 wagtail==8.1.1 djangorestframework==3.18.1 django-filter django-cms sphinx "
         "wtforms django-oscar django-two-factor-auth flask-security flask-appbuilder "
         "django-import-export django-taggit django-simple-history django-model-utils "
         "django-debug-toolbar humanize django-helpdesk django-phonenumber-field django-countries "
         "django-unfold django-jazzmin django-filer django-mptt django-axes django-treebeard "
         "flask-admin").split()
CHECK = ["django-allauth", *(f"jupyterlab-language-pack-{code}==4.5.post3" for code in (
    "es-ES fr-FR de-DE it-IT pt-BR ca-ES nl-NL pl-PL ro-RO da-DK no-NO fi-FI cs-CZ hu-HU tr-TR").split())]
_CODES = re.compile(r"%\(\w+\)[a-z]|%[a-z]|\{[^}]*\}|<[^>]*>|&\w+;|https?://\S+|\\[a-z]")


def _clean(text):
    return re.sub(r"\s+", " ", _CODES.sub(" ", text)).strip()


def texts(packages):
    """{idioma: [textos]} de los catálogos de esos paquetes."""
    found = collections.defaultdict(set)
    with tempfile.TemporaryDirectory() as folder:
        def fetch(package):
            subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary",
                            ":all:", "-d", folder, package], check=True)
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(fetch, packages))
        for path in sorted(Path(folder).glob("*.whl")):
            with zipfile.ZipFile(path) as wheel:
                for name in wheel.namelist():
                    match = re.search(r"/([a-z]{2})(?:[_-]\w+)?/LC_MESSAGES/.*\.mo$", name)
                    code = match and {"nb": "no"}.get(match[1], match[1])
                    if code not in LANGUAGES or code == "en":
                        continue
                    for key, value in gettext.GNUTranslations(io.BytesIO(wheel.read(name)))._catalog.items():
                        key = _clean((key if isinstance(key, str) else key[0]).split("\x04")[-1])
                        if not key:         # la cabecera del catálogo
                            continue
                        value = _clean(value)
                        if re.search(r"[^\W\d_]{2}", key):
                            found["en"].add(key)
                        if value.lower() != key.lower() and re.search(r"[^\W\d_]{2}", value):
                            found[code].add(value)
    return {code: sorted(found[code]) for code in LANGUAGES}


def learn(data):
    import scipy.sparse
    from sklearn.linear_model import LogisticRegression
    rng, rows, answers = random.Random(0), [], []
    for index, code in enumerate(LANGUAGES):
        for text in data[code]:
            words = text.split()
            rows.append(text)
            if len(words) > 3:          # y un trozo corto, que es lo difícil
                start = rng.randrange(len(words) - 1)
                rows.append(" ".join(words[start:start + rng.randint(1, 3)]))
        answers += [index] * (len(rows) - len(answers))
    found = [language.features(text) or ([], []) for text in rows]
    table = scipy.sparse.csr_matrix(
        (np.concatenate([v for _, v in found]), np.concatenate([c for c, _ in found]).astype(int),
         np.cumsum([0] + [len(c) for c, _ in found])), (len(rows), 1 << language.BITS))
    model = LogisticRegression(C=3, max_iter=60, class_weight="balanced", tol=1e-3).fit(table, answers)
    scale = np.abs(model.coef_).max() / 127
    np.savez_compressed(language.MODEL, languages=LANGUAGES, scale=scale, bias=model.intercept_.astype(np.float32),
                        weights=np.round(model.coef_ / scale).astype(np.int8))
    print(f"{language.MODEL.name}: {len(rows)} textos, {language.MODEL.stat().st_size / 1024:.0f} KB")


def check(data):
    rng = random.Random(1)
    print(f"{'aciertos (%)':<26}" + "".join(f"{code:>5}" for code in LANGUAGES))
    for name, least, most in (("1 palabra", 1, 1), ("2 o 3", 2, 3), ("4 a 7", 4, 7), ("8 o más", 8, 99)):
        line = f"{name:<26}"
        for code in LANGUAGES:
            chosen = [t for t in data[code] if least <= len(t.split()) <= most]
            right = sum(language.guess([t]) == [code] for t in chosen)
            line += f"{100 * right / len(chosen):5.0f}" if len(chosen) > 14 else "    -"
        print(line)
    for name, count, english in (("captura de 6 textos", 6, 0), ("captura de 30", 30, 0),
                                 ("30, la quinta parte inglés", 30, 6)):
        line, seconds = f"{name:<26}", 0
        for code in LANGUAGES:
            if len(data[code]) < 60:
                line += "    -"
                continue
            right = total = 0
            for _ in range(40):
                wanted = [(t, code) for t in rng.sample(data[code], count - english)]
                wanted += [(t, "en") for t in rng.sample(data["en"], english)]
                start = time.perf_counter()
                found = language.guess([t for t, _ in wanted])
                seconds += time.perf_counter() - start
                right += sum(a == b for a, (_, b) in zip(found, wanted))
                total += len(wanted)
            line += f"{100 * right / total:5.0f}"
        print(f"{line}   {1000 * seconds / 40 / len(LANGUAGES):.1f} ms")


if __name__ == "__main__":
    if sys.argv[1:] != ["medir"]:
        learn(texts(LEARN))
    check(texts(CHECK))
