"""Temporal: qué ajustes reducen la memoria, y qué cuestan."""

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
os.environ["PYTHONUTF8"] = "1"

OCR = ["openvino", "openvino-sin-cache", "openvino-cache-8", "onnxruntime"]
TRADUCTOR = ["normal", "sin-fast-mm", "1-hilo", "beam-1", "lotes-de-8"]


def now():
    import ctypes

    import medir

    class Me:
        _handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, os.getpid())

    return medir.memory(Me)


def report(kind, name, label, seconds=0.0):
    private, peak = now()
    print(f"dato  {kind:<9} {name:<20} {label:<22} {private:>5} MB  max {peak:>5}  "
          f"{seconds:6.2f} s", flush=True)


def ocr(name):
    import numpy as np

    import medir
    from core import ocr_engine

    if name.startswith("openvino-"):
        import openvino
        capacity = 0 if name == "openvino-sin-cache" else 8
        real = openvino.Core.compile_model

        def compile_model(self, model, device=None, config=None):
            print(f"dato  (cache={capacity} aplicada)")
            return real(self, model, device,
                        {**(config or {}), "CPU_RUNTIME_CACHE_CAPACITY": str(capacity)})

        openvino.Core.compile_model = compile_model
    ocr_engine._rapid = ocr_engine._build(name.split("-")[0])

    def read(width, height, shade):
        image = np.frombuffer(medir.picture(width, height), np.uint8)
        image = image.reshape(height, width, 4)[:, :, :3].copy()
        image[0, 0] = shade         # que no lo responda la caché de resultados
        ocr_engine.recognize(image)

    def run(label, sizes, shade):
        start = time.monotonic()
        for width, height in sizes:
            read(width, height, shade)
        report("ocr", name, label, time.monotonic() - start)

    sizes = [(700 + 97 * i, 300 + 53 * i) for i in range(12)]
    run("1920x1080", [(1920, 1080)], 1)
    run("3840x2160", [(3840, 2160)], 1)
    run("12 tamaños", sizes, 1)
    run("los mismos 12", sizes, 2)
    run("otra vez 1920x1080", [(1920, 1080)], 2)


def translator(name):
    from core import offline_translation

    if name == "1-hilo":
        import ctranslate2
        real = ctranslate2.Translator
        ctranslate2.Translator = lambda *a, **k: real(*a, **{**k, "intra_threads": 1})
    report("traductor", name, "antes de cargar")
    start = time.monotonic()
    offline_translation._load("es")
    report("traductor", name, "cargado", time.monotonic() - start)
    loaded, source, output = offline_translation._loaded["es"]
    real_batch = loaded.translate_batch

    class Wrapped:
        def translate_batch(self, batch, **options):
            if name == "beam-1":
                options["beam_size"] = 1
            if name == "lotes-de-8":
                options["max_batch_size"] = 8
            return real_batch(batch, **options)

    offline_translation._loaded["es"] = (Wrapped(), source, output)
    for count in (2, 40, 2):
        text = "\n".join(f"The weather is very nice today and the garden number {i} "
                         "looks beautiful." for i in range(count))
        start = time.monotonic()
        result = offline_translation.translate(text)
        report("traductor", name, f"{count} frases", time.monotonic() - start)
    print(f"dato  {name}: {result.splitlines()[0]}")


def main():
    if len(sys.argv) > 2:
        return (ocr if sys.argv[1] == "ocr" else translator)(sys.argv[2])
    from core import offline_translation
    offline_translation.download("es")
    for kind, names in (("ocr", OCR), ("traductor", TRADUCTOR)):
        for name in names:
            environment = dict(os.environ)
            if name == "sin-fast-mm":
                environment["MKL_DISABLE_FAST_MM"] = "1"
            subprocess.run([sys.executable, __file__, kind, name], env=environment,
                           check=False)


if __name__ == "__main__":
    main()
