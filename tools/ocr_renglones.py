"""1.500 renglones sueltos y variados: compara el lector con su versión a 8 bits.

    python tools/ocr_renglones.py [cuántos]

Es más exigente que una pantalla normal: letras, tamaños, colores, compresión e
idiomas al azar. También se probó leer con el modelo «tiny» y repasar con el
normal los renglones dudosos: para ir 1,6 veces más rápido, fallaba un 26 % más.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import ocr_engine  # noqa: E402
from ocr_bench import TEXTS, distance, normal, peak_memory  # noqa: E402

LATIN = ["segoeui.ttf", "segoeuib.ttf", "arial.ttf", "arialbd.ttf", "calibri.ttf", "verdana.ttf",
         "tahoma.ttf", "times.ttf", "georgia.ttf", "trebuc.ttf", "consola.ttf", "cour.ttf",
         "liberation/LiberationSans-Regular.ttf", "liberation/LiberationSerif-Regular.ttf",
         "dejavu/DejaVuSans.ttf", "dejavu/DejaVuSansMono.ttf"]
ASIAN = ["msyh.ttc", "simsun.ttc", "msgothic.ttc", "YuGothM.ttc",
         "../opentype/noto/NotoSansCJK-Regular.ttc"]
FOLDERS = [Path("C:/Windows/Fonts"), Path("/usr/share/fonts/truetype")]
WORDS = (
    "archivo guardar abrir cerrar ventana pantalla captura traducción configuración usuario contraseña "
    "búsqueda año niño señal último próximo éxito índice útil envío compañía todavía país día aquí más "
    "the quick brown settings update network cannot because through please enter your password download "
    "button window account security illustration willing filled million über größe straße schließen "
    "français élève être où garçon não ações português città perché università "
    "int const return function void null true import class public string").split()
CHINESE = "的一是在不了有和人这中大为上个国我以要他时来用们生到作地于出就分对成会可主发年动同工也能下过子说产种面而方后多定行学法所民得经设置保存打开文件"
KANA = "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをんがぎぐげござアイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワンガギグゴー"
PATTERNS = ["{}/{}/20{:02d}", "{},{} €", "{}:{:02d}", "v{}.{}.{}", "#{}-{}", "{} %", "192.168.{}.{}",
            "${}.{:02d}", "{}x{}"]


def fonts(names):
    return [str(folder / name) for folder in FOLDERS for name in names if (folder / name).is_file()]


def text(rng, asian):
    kind = rng.random()
    if asian and kind < .12:
        return "".join(rng.choice(list(CHINESE if rng.random() < .6 else KANA), rng.integers(2, 16)))
    if kind < .22:
        return str(rng.choice(PATTERNS)).format(*[int(n) for n in rng.integers(1, 60, 3)])
    if kind < .40:
        lines = [line for name, block in TEXTS.items() for line in block if name != "ruso y ucraniano"]
        return str(rng.choice(lines))
    words = [str(w) for w in rng.choice(WORDS, rng.integers(1, 9) if rng.random() < .6 else 1)]
    words[0] = words[0].capitalize() if rng.random() < .6 else words[0]
    line = " ".join(words)
    return [line, line + ".", f"¿{line}?", f"({line})", line.replace(" ", "_") + ".txt",
            line.upper() if "ß" not in line else line][int(rng.choice(6, p=[.5, .14, .1, .08, .08, .1]))]


def sample(rng, latin, asian):
    """(texto, recorte) con letra, tamaño, colores y estropicios al azar."""
    line = text(rng, asian)
    other = any(ord(c) > 0x3000 for c in line)
    size = max(12 if other else 9, int(rng.choice([9, 10, 11, 12, 13, 14, 15, 16, 18, 20, 24, 30])))
    face = ImageFont.truetype(str(rng.choice(asian if other else latin)), size)
    left, top, right, bottom = face.getbbox(line)
    pad = int(size * .25)
    width, height = int(right - left) + 2 * pad, int(bottom - top) + 2 * pad
    dark = rng.random() < .4
    paper = rng.integers(0, 70, 3) if dark else rng.integers(190, 256, 3)
    ink = rng.integers(185, 256, 3) if dark else rng.integers(0, 90, 3)
    image = np.full((height, width, 3), paper if rng.random() < .4 else paper[0], np.float32)
    if rng.random() < .25:
        image += np.linspace(-25, 25, width)[None, :, None]
    if rng.random() < .2:
        image += rng.normal(0, 7, image.shape)
    page = Image.fromarray(np.clip(image, 0, 255).astype(np.uint8))
    ImageDraw.Draw(page).text((pad - left, pad - top), line, font=face, fill=tuple(map(int, ink)))
    image, harm = np.array(page), rng.random()
    if harm < .2:
        quality = [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(35, 80))]
        image = cv2.imdecode(cv2.imencode(".jpg", image, quality)[1], 1)
    elif harm < .28:
        image = cv2.resize(cv2.resize(image, None, fx=.7, fy=.7, interpolation=cv2.INTER_AREA), (width, height))
    return line, image


VARIANTS = {    # cada una en su proceso: así la memoria es la suya
    "original": {"QUICKSNAP_OCR_FULL": "1"},
    "a 8 bits": {},
    "8 bits, tope": {"ONEDNN_MAX_CPU_ISA": "AVX512_CORE_FP16"},     # sin AMX
}


def samples(count):
    """(textos, recortes), siempre los mismos en el mismo equipo."""
    rng = np.random.default_rng(7)
    latin, asian = fonts(LATIN), fonts(ASIAN)
    lines, images = zip(*[sample(rng, latin, asian) for _ in range(count)])
    return [normal(line) for line in lines], list(images)


def read(count):
    """Lee los renglones y devuelve el resultado como JSON."""
    from rapidocr.ch_ppocr_rec.typings import TextRecInput
    images = samples(count)[1]
    start = time.perf_counter()
    reader = ocr_engine._build("openvino", detector=False).text_rec
    loaded = time.perf_counter() - start
    if type(reader).__name__ != "LineReader":
        raise SystemExit("No se ha usado OpenVINO")
    times = []
    for _ in range(3):      # la primera vez aún prepara tamaños
        start = time.perf_counter()
        found = reader(TextRecInput(images, True))
        times.append(time.perf_counter() - start)
    return json.dumps({"texts": [normal(t) for t in found.txts], "seconds": min(times),
                       "loaded": loaded, "memory": peak_memory()})


def endure(rounds):
    """Abre y usa los dos modelos una y otra vez en el mismo proceso."""
    from rapidocr.ch_ppocr_rec.typings import TextRecInput
    images = samples(120)[1]
    for number in range(rounds):
        for full in ("1", ""):
            os.environ["QUICKSNAP_OCR_FULL"] = full
            reader = ocr_engine._build("openvino", detector=number % 2 == 0).text_rec
            print(f"vuelta {number}, {'original' if full else '8 bits'}: abierto", flush=True)
            for start in range(0, len(images), 20):
                reader(TextRecInput(images[start:start + 20], True))


def endurance():
    """Un fallo de estas librerías cierra el programa entero: se busca a propósito."""
    for attempt in range(8):
        done = subprocess.run([sys.executable, "-X", "faulthandler", __file__, "3", "--aguante"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace")
        last = (done.stdout.splitlines() or ["nada"])[-1]
        print(f"aguante {attempt}: salida {done.returncode}, {last}", flush=True)
        if done.returncode:
            print(done.stderr[-3000:], flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    count = int(sys.argv[1]) if sys.argv[1:] else 1500
    lines = samples(count)[0]
    import openvino
    print(f"procesador: {os.environ.get('PROCESSOR_IDENTIFIER', '?')}, {os.cpu_count()} hilos, "
          f"{openvino.Core().get_property('CPU', 'OPTIMIZATION_CAPABILITIES')} · {count} renglones, "
          f"{len(fonts(LATIN))} letras latinas y {len(fonts(ASIAN))} asiáticas", flush=True)
    results = {}
    for name, extra in VARIANTS.items():
        done = subprocess.run([sys.executable, "-X", "faulthandler", __file__, str(count), "--leer"],
                              env={**os.environ, **extra}, capture_output=True, text=True, encoding="utf-8")
        if done.returncode:
            print(f"{name:<13} se cerró con {done.returncode}: {done.stderr[-1500:]}", flush=True)
            continue
        found = results[name] = json.loads(done.stdout.splitlines()[-1])
        wrong = [distance(a, b) for a, b in zip(lines, found["texts"])]
        print(f"{name:<13}{100 - 100 * sum(wrong) / sum(map(len, lines)):>7.2f} %"
              f"{sum(w > 0 for w in wrong):>6} con fallos{found['seconds']:>8.2f} s"
              f"   (carga {found['loaded']:.2f} s, memoria {found['memory']} MB)", flush=True)
    if {"original", "a 8 bits"} <= results.keys():
        pairs = zip(lines, results["original"]["texts"], results["a 8 bits"]["texts"])
        different = [row for row in pairs if row[1] != row[2]]
        print(f"Distintos: {len(different)}")
        for expected, original, light in different[:25]:
            print(f"   {expected!r}: original {original!r}, a 8 bits {light!r}")
    endurance()
    if len(results) < len(VARIANTS):
        raise SystemExit(1)


if __name__ == "__main__":
    if "--leer" in sys.argv:
        print(read(int(sys.argv[1])))
    elif "--aguante" in sys.argv:
        endure(int(sys.argv[1]))
    else:
        main()
