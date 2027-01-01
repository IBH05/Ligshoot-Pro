"""Renglones sueltos variados, y qué se gana repasando solo los dudosos.

    python tools/ocr_renglones.py [cuántos]

Lee todos con el modelo pequeño («tiny») y con el normal («small») y calcula,
para varios umbrales, el acierto y el tiempo de repasar con el normal los
renglones donde la letra menos segura del pequeño no llega al umbral.
"""

import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import ocr_engine  # noqa: E402
from ocr_bench import TEXTS, distance, normal  # noqa: E402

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


def read(size, images):
    from rapidocr import ModelType
    from rapidocr.ch_ppocr_rec.typings import TextRecInput
    reader = ocr_engine._build("openvino", {"Rec.model_type": ModelType[size]}, detector=False).text_rec
    reader(TextRecInput(images[:20], True))
    start = time.perf_counter()
    found = reader(TextRecInput(images, True))
    seconds = time.perf_counter() - start
    return [normal(t) for t in found.txts], found.scores, reader.weakest, seconds


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    count = int(sys.argv[1]) if sys.argv[1:] else 1500
    rng = np.random.default_rng(7)
    latin, asian = fonts(LATIN), fonts(ASIAN)
    samples = [sample(rng, latin, asian) for _ in range(count)]
    lines, images = [normal(t) for t, _ in samples], [image for _, image in samples]
    print(f"procesador: {os.environ.get('PROCESSOR_IDENTIFIER', '?')}, {os.cpu_count()} hilos · "
          f"{count} renglones, {len(latin)} letras latinas y {len(asian)} asiáticas")
    quick, _, weakest, quick_time = read("TINY", images)
    good, _, _, good_time = read("SMALL", images)
    letters = sum(map(len, lines))
    share = np.array([image.shape[1] / image.shape[0] for image in images])
    share = np.maximum(share, 128 / 48) / np.maximum(share, 128 / 48).sum()

    def row(name, texts, seconds, again=0.0):
        wrong = [distance(a, b) for a, b in zip(lines, texts)]
        print(f"{name:<18}{100 - 100 * sum(wrong) / letters:>8.2f} %{sum(w > 0 for w in wrong):>6} mal"
              f"{100 * again:>7.0f} % repasado{seconds:>8.2f} s")

    row("normal", good, good_time, 1)
    row("pequeño", quick, quick_time)
    for limit in (.5, .6, .7, .8, .85, .9, .95, .98, .99):
        weak = np.array(weakest) < limit
        row(f"repaso < {limit}", [g if w else q for w, q, g in zip(weak, quick, good)],
            quick_time + good_time * share[weak].sum(), weak.mean())
    print("Fallos muy seguros del pequeño que el normal acierta:")
    missed = [(t, q, w) for t, q, g, w in zip(lines, quick, good, weakest) if w >= .8 and q != t == g]
    for expected, got, sure in sorted(missed, key=lambda m: -m[2])[:25]:
        print(f"   {sure:.3f} {expected!r} -> {got!r}")


if __name__ == "__main__":
    main()
