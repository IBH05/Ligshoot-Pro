"""Botones, menús y avisos traducidos por personas: mide la traducción rápida.

    python tools/interfaz_bench.py            # inglés → español
    python tools/interfaz_bench.py fr         # francés → español (pasa por el inglés)

Los textos salen de JupyterLab, Django y Wagtail (licencia BSD), que se bajan de
PyPI. La mitad «ajuste» sirve para hacer arreglos; «reserva», para comprobarlos.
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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import offline_translation as offline  # noqa: E402
from ocr_bench import peak_memory  # noqa: E402
from translation_bench import chrf  # noqa: E402

PACKS = {"es": "es_ES", "fr": "fr_FR", "de": "de_DE", "pt": "pt_BR", "it": "it_IT", "ru": "ru_RU",
         "ja": "ja_JP", "zh": "zh_CN", "ko": "ko_KR"}
FOLDERS = {"pt": ("pt_BR",), "zh": ("zh_Hans", "zh_CN")}
JUPYTER, OTHERS = "4.5.post3", ("django==6.1.4", "wagtail==8.1.1")


def texts(*languages):
    """{texto en inglés: {idioma: traducción}} de esos idiomas."""
    found = collections.defaultdict(dict)
    with tempfile.TemporaryDirectory() as folder:
        wanted = [f"jupyterlab-language-pack-{PACKS[code].replace('_', '-')}=={JUPYTER}" for code in languages]
        subprocess.run([sys.executable, "-m", "pip", "download", "-q", "--no-deps", "--only-binary", ":all:",
                        "-d", folder, *wanted, *OTHERS], check=True)
        for path in sorted(Path(folder).glob("*.whl")):
            with zipfile.ZipFile(path) as wheel:
                for name in sorted(wheel.namelist()):
                    for code in languages:
                        folders = {code, PACKS[code], *FOLDERS.get(code, ())}
                        if name.endswith(".mo") and any(f"/{f}/LC_MESSAGES/" in name for f in folders):
                            catalog = gettext.GNUTranslations(io.BytesIO(wheel.read(name)))._catalog
                            for key, value in catalog.items():
                                key = key if isinstance(key, str) else key[0] if key[1] == 0 else ""
                                key = key.split("\x04")[-1]
                                if (re.search("[A-Za-z]{2}", key) and value and value != key
                                        and not re.search(r"[%{}<>\n|&\\]", key + value)):
                                    found[key].setdefault(code, value)
    return found


def report(name, rows, seconds):
    print(f"== {name}: {len(rows)} textos en {seconds:.1f} s")
    groups = {"todo": rows}
    for label, least, most in (("1 palabra", 1, 1), ("2 o 3", 2, 3), ("4 a 7", 4, 7), ("más", 8, 999)):
        groups[label] = [row for row in rows if least <= len(row[0].split()) <= most]
    for label, chosen in groups.items():
        for part, half in (("ajuste", chosen[::2]), ("reserva", chosen[1::2])):
            same = sum(a.strip(" .").lower() == b.strip(" .").lower() for _, a, b in half)
            print(f"   {label:<10}{part:<9}{len(half):>5}  chrF {chrf([r[2] for r in half], [r[1] for r in half]):5.1f}"
                  f"   clavadas {100 * same / max(1, len(half)):.1f} %", flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    source = (sys.argv[1:] or ["en"])[0]
    found = texts(*({"es", source} - {"en"}))
    pairs = sorted({(key if source == "en" else value[source], value["es"])
                    for key, value in found.items() if "es" in value and (source == "en" or source in value)})
    random.Random(1).shuffle(pairs)
    for code in {"es", source} - {"en"}:
        if not offline.downloaded(code):
            offline.download(code)
    offline.translate("Ready to start", "es", "en")
    start = time.perf_counter()
    made = offline.translate("\n".join(a for a, _ in pairs), "es", source).split("\n")
    report(f"{source} → es", [(a, b, c) for (a, b), c in zip(pairs, made)], time.perf_counter() - start)
    print(f"   memoria máxima {peak_memory()} MB")
    for (a, b), c in list(zip(pairs, made))[:120:2]:
        if b.lower() != c.lower():
            print(f"   {a!r} -> {c!r}   [{b}]")


if __name__ == "__main__":
    main()
