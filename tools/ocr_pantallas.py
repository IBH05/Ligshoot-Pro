"""Pantallas inventadas con texto en sitios conocidos: cuánto encuentra el buscador.

    python tools/ocr_pantallas.py [cuántas]

Compara el modelo que trae RapidOCR con el de 8 bits: renglones encontrados,
los que salen enteros, los que sobran, lo que tarda y la memoria.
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
from ocr_bench import peak_memory  # noqa: E402
from ocr_dificil import background  # noqa: E402
from ocr_renglones import ASIAN, LATIN, fonts, text  # noqa: E402

SIZES = [(1280, 736), (1920, 1080), (1100, 620), (800, 500), (640, 360), (480, 900)]


def screen(rng, size=None, letters=None):
    """(imagen, cajas): fondo, paneles y renglones de varios tamaños sin pisarse."""
    width, height = size or SIZES[rng.integers(0, len(SIZES))]
    latin, asian = fonts(LATIN), fonts(ASIAN)
    kind = rng.random()
    if kind < .15:
        paper = background("foto", height, width, rng)
    elif kind < .25:
        paper = background("degradado", height, width, rng)
    else:
        color = rng.integers(225, 256, 3) if rng.random() < .6 else rng.integers(10, 60, 3)
        paper = np.full((height, width, 3), color, np.uint8)
    image = Image.fromarray(paper.copy())
    draw, boxes = ImageDraw.Draw(image), []
    for _ in range(rng.integers(0, 7)):         # ventanas, botones y recuadros
        x, y = int(rng.integers(0, width)), int(rng.integers(0, height))
        color = tuple(int(v) for v in rng.integers(0, 256, 3))
        draw.rectangle([x, y, x + int(rng.integers(40, width // 2)), y + int(rng.integers(20, height // 2))],
                       fill=color if rng.random() < .6 else None, outline=color)
    used = np.zeros((height, width), bool)
    usual = letters or int(rng.integers(9, 20))
    for _ in range(int(rng.integers(8, 90))):
        line = text(rng, bool(asian))
        other = any(ord(c) > 0x3000 for c in line)
        points = usual if rng.random() < .75 else int(rng.integers(letters or 8, 44))
        face = ImageFont.truetype(str(rng.choice(asian if other else latin)), points)
        left, top, right, bottom = (int(v) for v in face.getbbox(line))
        x = int(rng.integers(2, max(3, width - (right - left) - 4)))
        y = int(rng.integers(2, max(3, height - bottom - 4)))
        place = slice(max(0, y - 3), y + bottom + 4), slice(max(0, x - 8), x + right + 8)
        if right - left + 6 >= width or used[place].any():
            continue
        used[place] = True
        under = np.asarray(image.crop((x, y, x + right, y + bottom + 1))).astype(int)
        if under.std() > 60:
            continue
        ink = int(rng.integers(150, 256)) if under.mean() < 110 else int(rng.integers(0, 100))
        draw.text((x, y), line, font=face,
                  fill=tuple(int(np.clip(ink + v, 0, 255)) for v in rng.integers(-25, 26, 3)))
        boxes.append((x + left, y + top, x + right, y + bottom, line))
    image = np.array(image)
    if rng.random() < .25:
        quality = [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(35, 85))]
        image = cv2.imdecode(cv2.imencode(".jpg", image, quality)[1], cv2.IMREAD_COLOR)
    return image, boxes


def compare(places, found):
    """(encontrados, enteros, sobrantes) de una pantalla."""
    hits = whole = 0
    for x1, y1, x2, y2, _ in places:
        best = 0
        for a1, b1, a2, b2 in found:
            across = max(0, min(x2, a2) - max(x1, a1)) / (x2 - x1)
            down = max(0, min(y2, b2) - max(y1, b1)) / (y2 - y1)
            if down > .7 and b2 - b1 < 3.5 * (y2 - y1) + 6:
                best = max(best, across)
        hits += best > .5
        whole += best > .97
    return hits, whole, max(0, len(found) - hits)


GROUPS = {"capturas de todo tipo": (1, None, None), "1080p, letra de 12": (8, (1920, 1080), 12),
          "1440p, letra de 12": (12, (2560, 1440), 12), "4K, letra de 24": (15, (3840, 2160), 24),
          "4K, letra de 12": (15, (3840, 2160), 12)}


def measure(count):
    find = ocr_engine._engine().text_det
    found = {}
    for name, (fewer, size, letters) in GROUPS.items():
        rng = np.random.default_rng(777)
        total, results, times = 0, np.zeros(3, int), []
        for _ in range(max(3, count // fewer)):
            image, places = screen(rng, size, letters)
            start = time.perf_counter()
            boxes = find(image).boxes
            times.append(1000 * (time.perf_counter() - start))
            boxes = [] if boxes is None else [(*b.min(0), *b.max(0)) for b in boxes]
            results += compare(places, boxes)
            total += len(places)
        found[name] = [total, *results.tolist(), sorted(times)[len(times) // 2]]
    return {"grupos": found, "MB": peak_memory()}


def main():
    count = int(sys.argv[1]) if sys.argv[1:] else 90
    if os.environ.get("QUICKSNAP_PANTALLAS"):
        print(json.dumps(measure(count)))
        return
    print(f"{'':<12}{'':<24}{'encontrados':>13}{'enteros':>10}{'sobran':>8}{'tiempo':>9}")
    for name, full in (("el original", "1"), ("a 8 bits", "")):
        answer = subprocess.run([sys.executable, __file__, str(count)], capture_output=True, text=True,
                                env={**os.environ, "QUICKSNAP_PANTALLAS": "1", "QUICKSNAP_OCR_FULL": full})
        if answer.returncode:
            sys.exit(answer.stderr)
        result = json.loads(answer.stdout.splitlines()[-1])
        for group, (total, hits, whole, extra, ms) in result["grupos"].items():
            print(f"{name:<12}{group:<24}{100 * hits / total:>11.2f} %{100 * whole / total:>8.2f} %"
                  f"{extra:>8}{ms:>6.0f} ms")
        print(f"{name:<12}memoria máxima {result['MB']:.0f} MB")


if __name__ == "__main__":
    main()
