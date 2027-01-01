"""Compara ajustes del traductor sin internet en una pantalla llena de frases.

    python tools/translation_ajustes.py

Dice cuánto tarda, cuánto acierta (chrF) y cuánta memoria ocupa cada ajuste.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import offline_translation as offline  # noqa: E402
from ocr_bench import peak_memory  # noqa: E402
from translation_bench import PAIRS, chrf  # noqa: E402
from translation_dificil import CASES, RESERVE  # noqa: E402

# nombre -> (trabajadores, hilos de cada uno, haces, frases por tanda o 0)
SETTINGS = {
    "1x4 haz 4": (1, 4, 4, 0),
    "1x2 haz 4": (1, 2, 4, 0),
    "1x4 haz 4, de 8": (1, 4, 4, 8),
    "2x2 haz 4, de 8": (2, 2, 4, 8),
    "2x1 haz 4, de 4": (2, 1, 4, 4),
    "4x1 haz 4, de 4": (4, 1, 4, 4),
    "4x1 haz 4, de 8": (4, 1, 4, 8),
    "4x1 haz 2, de 4": (4, 1, 2, 4),
    "4x1 haz 1, de 4": (4, 1, 1, 4),
}


def page(target):
    """[(original, referencia)]: textos cortos de interfaz y frases largas."""
    source = "en" if target == "es" else "es"
    pairs = [pair if target == "es" else pair[::-1] for pair in PAIRS]
    return pairs + [(text, reference) for a, b, text, reference in CASES + RESERVE
                    if (a, b) == (source, target)]


def measure(name):
    import ctranslate2
    workers, threads, beams, size = SETTINGS[name]
    result = {"name": name}
    for target in ("es", "en"):
        pairs = page(target)
        offline._load(target)
        _, *coders = offline._loaded[target]
        model = ctranslate2.Translator(str(offline.folder(target)), compute_type="int8",
                                       inter_threads=workers, intra_threads=threads)

        class Tuned:
            @staticmethod
            def translate_batch(sentences, **options):
                return model.translate_batch(
                    sentences, **{**options, "beam_size": beams, "max_batch_size": size})

        offline._loaded[target] = (Tuned, *coders)
        offline.translate(pairs[0][0], target)
        seconds = []
        for _ in range(3):
            start = time.perf_counter()
            found = offline.translate("\n".join(text for text, _ in pairs), target).split("\n")
            seconds.append(time.perf_counter() - start)
        result[target] = (round(min(seconds), 2), round(chrf(found, [r for _, r in pairs]), 1), len(pairs))
    return {**result, "memory": peak_memory()}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:]:
        print(json.dumps(measure(sys.argv[1])))
        return
    for target in ("es", "en"):
        if not offline.installed(target):
            offline.download(target)
    print(f"procesador: {os.environ.get('PROCESSOR_IDENTIFIER', '?')}, {os.cpu_count()} hilos")
    for name in SETTINGS:       # cada uno en su proceso: la memoria no se mezcla
        run = subprocess.run([sys.executable, __file__, name], capture_output=True, text=True, encoding="utf-8")
        if run.returncode:
            print(f"{name}: no se pudo medir\n{run.stderr[-800:]}")
            continue
        found = json.loads(run.stdout.splitlines()[-1])
        print(f"{name:<18}" + "".join(
            f"  → {t}: {found[t][0]:5.2f} s ({found[t][2]} frases), chrF {found[t][1]}" for t in ("es", "en"))
            + f"   {found['memory']} MB", flush=True)


if __name__ == "__main__":
    main()
