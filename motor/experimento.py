"""Temporal: qué ajustes reducen la memoria, y qué cuestan."""

import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
os.environ["PYTHONUTF8"] = "1"

OCR = ["openvino", "openvino-sin-cache", "openvino-ajustado", "onnxruntime"]
TRADUCTOR = ["normal", "sin-mkl", "con-mkl"]
VARIABLES = {"sin-mkl": {"CT2_USE_MKL": "0"}, "con-mkl": {"CT2_USE_MKL": "1"},
             "isa-avx": {"CT2_FORCE_CPU_ISA": "AVX"}}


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
        capacity = 0
        extra = ({"INFERENCE_NUM_THREADS": "4", "NUM_STREAMS": "1"}
                 if name == "openvino-ajustado" else {})
        real = openvino.Core.compile_model

        def compile_model(self, model, device_name=None, config=None):
            print(f"dato  (cache={capacity} aplicada)")
            return real(self, model, device_name,
                        {**(config or {}), "CPU_RUNTIME_CACHE_CAPACITY": str(capacity), **extra})

        openvino.Core.compile_model = compile_model
    ocr_engine._rapid = ocr_engine._build(name.split("-")[0])

    def read(width, height, shade):
        image = np.frombuffer(medir.picture(width, height), np.uint8)
        image = image.reshape(height, width, 4)[:, :, :3].copy()
        image[0, 0] = shade         # que no lo responda la caché de resultados
        assert ocr_engine._rapid_lines(image), "no leyó nada"  # sin respaldo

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

    import platform

    import ctranslate2
    if name == "int8_float32":
        real = ctranslate2.Translator
        ctranslate2.Translator = lambda *a, **k: real(*a, **{**k, "compute_type": name})
    if name == "normal":
        print(f"dato  CPU {platform.processor()} · ctranslate2 {ctranslate2.__version__} · "
              f"{ctranslate2.get_supported_compute_types('cpu')}")
        for file in offline_translation.folder("es").iterdir():
            print(f"dato  {file.name}: {file.stat().st_size >> 20} MB")
    report("traductor", name, "antes de cargar")
    start = time.monotonic()
    offline_translation._load("es")
    report("traductor", name, "cargado", time.monotonic() - start)
    print(f"dato  {name}: usa {offline_translation._loaded['es'][0].compute_type}")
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
            environment.update(VARIABLES.get(name, {}))
            if name == "normal":
                environment["CT2_VERBOSE"] = "1"
            subprocess.run([sys.executable, __file__, kind, name], env=environment,
                           check=False)


if __name__ == "__main__":
    main()
