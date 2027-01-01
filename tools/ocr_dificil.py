"""Banco del lector con imágenes difíciles: fotos, vídeo, degradados, giros.

    python tools/ocr_dificil.py                       # el lector tal como está
    python tools/ocr_dificil.py --model medium        # otro tamaño de PP-OCRv6

El banco normal ya pasa del 99 %: con este se ve dónde falla de verdad.
"""

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import ocr_engine  # noqa: E402
from ocr_bench import FONTS, distance, font, normal, peak_memory  # noqa: E402

TEXTS = [
    ["¡Última oportunidad! Hasta 50 % de descuento", "Envío gratis a partir de 25 €", "¿Necesitas ayuda? Escríbenos"],
    ["I can't believe you did that.", "We were supposed to leave at 7:45!", "— Don't worry, it's fine."],
    ["Factura Nº 2024-00871", "Subtotal: 1.032,64 €   IVA 21 %: 216,85 €", "Vence el 15/03/2025"],
    ["Niño pequeño, corazón y canción", "El pingüino comió piñas en Logroño", "Ningún avión salió después"],
]


def background(kind, height, width, rng):
    """Fondo en color: foto, degradado o liso."""
    if kind == "foto":
        small = rng.integers(20, 200, (height // 40 + 2, width // 40 + 2, 3), np.uint8)
        image = cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)
        noise = rng.normal(0, 9, image.shape)
        return np.clip(image + noise, 0, 255).astype(np.uint8)
    if kind == "degradado":
        ramp = np.linspace(0, 1, width)[None, :, None]
        a, b = np.array([200, 60, 40]), np.array([60, 90, 230])
        return np.repeat(a * (1 - ramp) + b * ramp, height, 0).astype(np.uint8)
    return np.full((height, width, 3), kind, np.uint8)


def draw(lines, size, ink, kind, rng, face=0, outline=0):
    letters = font(FONTS[face], size)
    width = int(max(letters.getlength(line) for line in lines)) + 5 * size
    height = size * 2 * len(lines) + 3 * size
    image = Image.fromarray(background(kind, height, width, rng))
    pen = ImageDraw.Draw(image)
    for row, line in enumerate(lines):
        pen.text((2 * size, int(size * (1.2 + 2 * row))), line, font=letters, fill=ink,
                 stroke_width=outline, stroke_fill=(0, 0, 0))
    return np.array(image)


def jpeg(image, quality):
    return cv2.imdecode(cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], 1)


def scaled(image, factor):
    small = cv2.resize(image, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    return cv2.resize(small, image.shape[1::-1], interpolation=cv2.INTER_LINEAR)


def turned(image, degrees):
    height, width = image.shape[:2]
    side = int(width * abs(np.sin(np.radians(degrees)))) + 10
    image = cv2.copyMakeBorder(image, side, side, 10, 10, cv2.BORDER_REPLICATE)
    height, width = image.shape[:2]
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), degrees, 1)
    return cv2.warpAffine(image, matrix, (width, height), borderMode=cv2.BORDER_REPLICATE)


def tilted(image):
    """Foto de una pantalla, de lado."""
    height, width = image.shape[:2]
    corners = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    seen = np.float32([[0, height * .12], [width * .93, 0], [width * .96, height], [width * .02, height * .85]])
    warped = cv2.warpPerspective(image, cv2.getPerspectiveTransform(corners, seen), (width, height),
                                 borderMode=cv2.BORDER_REPLICATE)
    return jpeg(cv2.GaussianBlur(warped, (3, 3), 0), 60)


WHITE, DARK = (255, 255, 255), (25, 25, 25)
CASES = {
    "subtítulo sobre vídeo": lambda t, r: jpeg(draw(t, 22, WHITE, "foto", r, outline=2), 45),
    "blanco sobre foto": lambda t, r: draw(t, 18, WHITE, "foto", r),
    "sobre degradado": lambda t, r: draw(t, 16, WHITE, "degradado", r, face=1),
    "color sobre color": lambda t, r: draw(t, 15, (90, 90, 220), (225, 200, 150), r, face=1),
    "muy poco contraste": lambda t, r: draw(t, 14, (190, 190, 190), 230, r),
    "ampliada y borrosa": lambda t, r: scaled(draw(t, 20, DARK, 245, r), 0.5),
    "diminuta 8": lambda t, r: draw(t, 8, DARK, 255, r),
    "jpeg muy comprimido": lambda t, r: jpeg(draw(t, 14, DARK, 250, r), 20),
    "girada 4°": lambda t, r: turned(draw(t, 18, DARK, 245, r), 4),
    "foto de pantalla": lambda t, r: tilted(draw(t, 20, (220, 220, 220), 30, r)),
    "monoespaciada oscura": lambda t, r: draw(t, 12, (120, 200, 120), 25, r, face=2),
}


def choose(size):
    from rapidocr import LangRec, ModelType, OCRVersion
    overrides = {"Rec.lang_type": LangRec.CH}
    for stage in ("Det", "Rec"):
        overrides[f"{stage}.ocr_version"] = OCRVersion.PPOCRV6
        overrides[f"{stage}.model_type"] = ModelType[size.upper()]
    ocr_engine._engine()        # decide entre OpenVINO y ONNX Runtime
    ocr_engine._rapid = ocr_engine._build(ocr_engine.backend, overrides)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=("small", "medium"))
    parser.add_argument("--save", help="carpeta donde guardar las imágenes")
    options = parser.parse_args()
    if options.model:
        choose(options.model)
    total, seconds = [0, 0], []
    for name, make in CASES.items():
        wrong = size = 0
        examples = []
        for index, lines in enumerate(TEXTS):
            image = make(lines, np.random.default_rng(index))
            if options.save:
                Path(options.save).mkdir(parents=True, exist_ok=True)
                cv2.imencode(".png", image)[1].tofile(str(Path(options.save) / f"{name}-{index}.png"))
            start = time.perf_counter()
            found = ocr_engine.join_rows(ocr_engine._rapid_lines(image))
            seconds.append(time.perf_counter() - start)
            expected, got = normal(" ".join(lines)), normal(" ".join(t for t, _ in found))
            errors = min(distance(expected, got), len(expected))
            wrong, size = wrong + errors, size + len(expected)
            if errors:
                examples.append(f"      {errors:>3}  {got!r}")
        total = [total[0] + wrong, total[1] + size]
        print(f"{name:<24}{100 * (1 - wrong / size):>7.2f}")
        print("\n".join(examples[:2])) if examples else None
    print(f"{'TOTAL':<24}{100 * (1 - total[0] / total[1]):>7.2f}   "
          f"{sum(seconds) / len(seconds):.3f} s por imagen, {peak_memory()} MB, {ocr_engine.backend}")


if __name__ == "__main__":
    main()
