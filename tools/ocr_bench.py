"""Banco de pruebas del lector: cuánto acierta, cuánto tarda y cuánto ocupa.

Dibuja páginas como las de una pantalla (tamaños pequeños, tema claro y
oscuro, poco contraste, JPEG), las lee y compara letra a letra.

    python tools/ocr_bench.py                    # todos los modelos
    python tools/ocr_bench.py --model v6-tiny   # uno (así mide bien la memoria)
"""

import argparse
import json
import os
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import ocr_engine  # noqa: E402

TEXTS = {
    "español": [
        "La reunión se movió al miércoles a las 16:30.",
        "¿Dónde guardaste el informe de la compañía?",
        "Además, añadió que el envío llegará mañana.",
        "Configuración · Privacidad y seguridad",
        "Total a pagar: 1.248,50 € (IVA incluido)",
        "¡Atención! La sesión expirará en 5 minutos.",
    ],
    "inglés": [
        "The quarterly report is due on Friday morning.",
        "Settings > Network & Internet > Advanced options",
        "Unable to connect. Check your password and retry.",
        "Downloading 3 of 12 files (45.7 MB remaining)",
        "Sign in to continue, or create a new account.",
        "Your order #A-20931 has shipped from Illinois.",
    ],
    "francés, alemán y portugués": [
        "Veuillez réessayer après avoir vérifié l'adresse.",
        "Les paramètres ont été enregistrés avec succès.",
        "Bitte überprüfen Sie die Größe der Datei.",
        "Schließen Sie das Fenster, um fortzufahren.",
        "Não foi possível concluir a instalação.",
        "Informações sobre a sua subscrição anual",
    ],
    "código, rutas y datos": [
        "for (let i = 0; i < items.length; i++) {",
        "C:\\Users\\ana\\Documents\\notas_v2.txt",
        "https://example.com/api?id=42&lang=es",
        "soporte.tecnico@empresa.com  +34 600 123 456",
        "ERROR 0x80070057: invalid_parameter (O0 l1 I|)",
        "git commit -m \"fix: null check\" && git push",
    ],
    "ruso y ucraniano": [
        "Не удалось подключиться к серверу.",
        "Настройки сохранены, перезапустите программу.",
        "Введіть пароль, щоб продовжити.",
        "Прошивка и драйверы для модуля",
    ],
}
# (nombre, tamaño en px, texto, fondo, JPEG)
STYLES = [
    ("normal 14", 14, 20, 255, None),
    ("pequeña 11", 11, 30, 250, None),
    ("oscuro 13", 13, 220, 30, None),
    ("poco contraste 14", 14, 130, 215, None),
    ("jpeg 13", 13, 40, 245, 55),
    ("grande 24", 24, 10, 255, None),
    ("diminuta 9", 9, 20, 255, None),
]
FONTS = [("segoeui.ttf", "DejaVuSans.ttf"), ("arial.ttf", "DejaVuSans.ttf"),
         ("consola.ttf", "DejaVuSansMono.ttf")]
# nombre -> (tamaño, a 8 bits, renglones a la vez; None: los que use la app;
# 0: por tandas, como viene en RapidOCR)
MODELS = {
    "el actual": ("SMALL", True, None),
    "sin 8 bits": ("SMALL", False, None),
    "por tandas": ("SMALL", False, 0),
    "v6-tiny": ("TINY", False, None),
}


def font(names, size):
    for name in names:
        for folder in ("C:/Windows/Fonts", "/usr/share/fonts/truetype/dejavu"):
            path = Path(folder) / name
            if path.is_file():
                return ImageFont.truetype(str(path), size)
    raise SystemExit(f"Falta la fuente {names}")


def page(lines, names, size, ink, paper, jpeg):
    face = font(names, size)
    width = int(max(face.getlength(line) for line in lines)) + 4 * size
    image = Image.new("L", (width, size * 2 * len(lines) + 2 * size), paper)
    draw = ImageDraw.Draw(image)
    for row, line in enumerate(lines):
        draw.text((2 * size, size + row * 2 * size), line, font=face, fill=ink)
    out = cv2.cvtColor(np.array(image), cv2.COLOR_GRAY2BGR)
    if jpeg:
        ok, data = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, jpeg])
        out = cv2.imdecode(data, cv2.IMREAD_COLOR)
    return out


def pages():
    for text_index, (kind, lines) in enumerate(TEXTS.items()):
        for style_index, (style, *look) in enumerate(STYLES):
            names = FONTS[(text_index + style_index) % len(FONTS)]
            if kind.startswith("código"):
                names = FONTS[2]
            yield kind, style, lines, page(lines, names, *look)


def screens():
    """Pantalla completa: se reduce antes de buscar el texto."""
    lines = [line for block in TEXTS.values() for line in block]
    for name, (width, height), size in (("pantalla 1080p", (1920, 1080), 13),
                                        ("pantalla 4K", (3840, 2160), 21)):
        image = np.full((height, width, 3), 255, np.uint8)
        text = page(lines, FONTS[0], size, 20, 255, None)
        image[80:80 + text.shape[0], 120:120 + text.shape[1]] = text
        yield "todo junto", name, lines, image


def normal(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def distance(a, b):
    """Letras que hay que cambiar, poner o quitar para pasar de `a` a `b`."""
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1,
                               previous[j - 1] + (x != y)))
        previous = current
    return previous[-1]


def peak_memory():
    """MB máximos que ha ocupado este proceso."""
    if sys.platform == "win32":
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "motor"))
        import ctypes
        from medir import Counters
        counters = Counters(cb=ctypes.sizeof(Counters))
        kernel = ctypes.WinDLL("kernel32")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        query = ctypes.WinDLL("psapi").GetProcessMemoryInfo
        query.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong]
        query(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
        return counters.peak_pagefile >> 20
    import resource
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss >> 10


def full_screen():
    """1920×1080 sin un hueco libre: unos 140 textos."""
    lines = [line for block in TEXTS.values() for line in block if not ocr_engine._mostly_cyrillic(line)]
    image = Image.new("L", (1920, 1080), 250)
    draw, face = ImageDraw.Draw(image), font(FONTS[0], 14)
    spots = [(x, y) for y in range(20, 1052, 30) for x in range(20, 1556, 392)]
    for index, spot in enumerate(spots):
        draw.text(spot, lines[index % len(lines)], font=face, fill=20)
    return cv2.cvtColor(np.array(image), cv2.COLOR_GRAY2BGR), len(spots)


def measure(model):
    size, light, at_once = MODELS[model]
    os.environ["QUICKSNAP_OCR_FULL"] = "" if light else "1"
    from rapidocr import ModelType, RapidOCR
    from core import line_reader
    overrides = {f"{stage}.model_type": ModelType[size] for stage in ("Det", "Rec")}
    if at_once:
        line_reader.MAX_STREAMS = at_once
    try:
        engine = ocr_engine._build("openvino", overrides)
    except ImportError:
        engine = ocr_engine._build("onnxruntime", overrides)
    if at_once == 0:
        engine.text_rec = None
        engine.text_rec = RapidOCR._load_rec_model(engine)
    ocr_engine._rapid, ocr_engine.backend = engine, "openvino"
    samples = list(pages()) + list(screens())
    ocr_engine._rapid_lines(samples[0][3])          # la primera carga, aparte
    groups, errors, seconds, examples = {}, {}, [], []
    for kind, style, lines, image in samples:
        start = time.perf_counter()
        found = ocr_engine.join_rows(ocr_engine._rapid_lines(image))
        seconds.append(time.perf_counter() - start)
        expected = normal(" ".join(lines))
        got = normal(" ".join(text for text, _ in found))
        wrong = min(distance(expected, got), len(expected))
        for key in (kind, style, "total"):
            total = groups.setdefault(key, [0, 0])
            total[0] += wrong
            total[1] += len(expected)
        # Acentos y signos propios del idioma que se pierden.
        for letter in {c for c in expected if ord(c) > 127}:
            lost = max(0, expected.count(letter) - got.count(letter))
            errors[letter] = errors.get(letter, 0) + lost
        if wrong and len(examples) < 8:
            for line in lines:
                best = min((normal(t) for t, _ in found),
                           key=lambda t: distance(normal(line), t), default="")
                if best != normal(line):
                    examples.append(f"[{style}] {line!r} -> {best!r}")
                    break
    full, count = full_screen()
    times = []
    for _ in range(3):
        start = time.perf_counter()
        ocr_engine._rapid_lines(full, [])
        times.append(time.perf_counter() - start)
    return {
        "model": model, "full": round(min(times), 2), "count": count,
        "accuracy": {k: round(100 * (1 - w / n), 2) for k, (w, n) in groups.items()},
        "seconds": round(sum(seconds) / len(seconds), 3),
        "memory": peak_memory(),
        "lost": dict(sorted(errors.items(), key=lambda e: -e[1])[:10]),
        "examples": examples,
    }


def report(results):
    keys = list(results[0]["accuracy"])
    print(f"{'aciertos (% de letras)':<30}" + "".join(f"{r['model']:>12}" for r in results))
    for key in keys:
        print(f"{key:<30}" + "".join(f"{r['accuracy'][key]:>12.2f}" for r in results))
    print(f"{'segundos por imagen':<30}" + "".join(f"{r['seconds']:>12.3f}" for r in results))
    print(f"{'pantalla llena (segundos)':<30}" + "".join(f"{r['full']:>12.2f}" for r in results)
          + f"   {results[0]['count']} textos")
    print(f"{'memoria máxima (MB)':<30}" + "".join(f"{r['memory']:>12}" for r in results))
    for result in results:
        print(f"\n{result['model']}: signos perdidos {result['lost']}")
        for example in result["examples"]:
            print("  ", example)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--json", action="store_true")
    options = parser.parse_args()
    if options.model and options.json:
        print(json.dumps(measure(options.model)))
        return
    results = []
    for model in [options.model] if options.model else MODELS:
        # Cada uno en su proceso: la memoria no se mezcla.
        run = subprocess.run(
            [sys.executable, __file__, "--model", model, "--json"],
            capture_output=True, text=True, encoding="utf-8")
        if run.returncode:
            print(f"{model}: no se pudo medir\n{run.stderr[-1500:]}")
            continue
        results.append(json.loads(run.stdout.splitlines()[-1]))
    if not results:
        raise SystemExit(1)
    print(f"procesador: {os.environ.get('PROCESSOR_IDENTIFIER', '?')}, {os.cpu_count()} hilos")
    report(results)


if __name__ == "__main__":
    main()
