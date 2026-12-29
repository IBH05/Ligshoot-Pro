"""Azure opcional: leer la imagen y traducir, con la clave del usuario.

Cada envío se apunta antes de salir y no se hace si pasaría del tope del mes,
para no salirse de lo gratuito. Los formatos son los de Translator v3 e Image
Analysis 4.0.
"""

import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

import cv2
import numpy as np

from core import ocr_engine

log = logging.getLogger(__name__)
TRANSLATE_URL = "https://api.cognitive.microsofttranslator.com/translate"
READ_PATH = "/computervision/imageanalysis:analyze?api-version=2023-10-01&features=read"
# Solo a Azure: la clave no puede acabar en otro sitio.
_ENDPOINT = re.compile(r"^https://[a-z0-9-]+\.cognitiveservices\.azure\.com$")
MAX_CHARS = 45_000       # por petición
MAX_ITEMS = 900
MAX_UPLOAD = 4_000_000   # bytes de imagen
MIN_SIDE = 50
TIMEOUT = 20


class AzureError(RuntimeError):
    """Con un mensaje que se le puede enseñar al usuario."""


# -- consumo del mes ---------------------------------------------------
def load_usage(path):
    """{"AAAA-MM-DD": {"chars": n, "images": n}}. Ilegible no es cero."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not all(isinstance(day, dict) for day in data.values()):
            raise ValueError
        return data
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, AttributeError) as exc:
        raise AzureError(
            "No se puede leer el contador de uso; por seguridad no se envía "
            "nada a Azure. Ponlo a cero en Ajustes.") from exc


def reserve(path, kind, amount, limit, today=None):
    """Apunta `amount` de `kind` si cabe en el tope de este mes."""
    today = (today or date.today()).isoformat()
    days = load_usage(path)
    days = {day: used for day, used in days.items() if day[:7] == today[:7]}
    used = sum(day.get(kind, 0) for day in days.values())
    if used + amount > limit:
        raise AzureError("se alcanzó el tope de este mes")
    entry = days.setdefault(today, {})
    entry[kind] = entry.get(kind, 0) + amount
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(days), encoding="utf-8")
    os.replace(temporary, path)


# -- peticiones --------------------------------------------------------
def _post(url, headers, body):
    request = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        reason = {401: "la clave o la región no son correctas",
                  403: "Azure rechazó la petición (¿cuota gratuita agotada?)",
                  429: "Azure pide esperar: demasiadas peticiones"}
        raise AzureError(reason.get(exc.code, f"Azure respondió {exc.code}")) from exc
    except (OSError, ValueError) as exc:
        raise AzureError("no se pudo conectar con Azure") from exc


def _chunks(texts):
    chunk, size = [], 0
    for text in texts:
        if chunk and (size + len(text) > MAX_CHARS or len(chunk) == MAX_ITEMS):
            yield chunk
            chunk, size = [], 0
        chunk.append(text)
        size += len(text)
    if chunk:
        yield chunk


def translate(texts, target, config):
    """Las traducciones de `texts`, en el mismo orden."""
    if any(len(text) > MAX_CHARS for text in texts):
        raise AzureError("hay un párrafo demasiado largo")
    reserve(config["usage"], "chars", sum(map(len, texts)), config["limit"])
    headers = {"Ocp-Apim-Subscription-Key": config["key"],
               "Content-Type": "application/json; charset=UTF-8"}
    if config.get("region"):
        headers["Ocp-Apim-Subscription-Region"] = config["region"]
    url = f"{TRANSLATE_URL}?{urllib.parse.urlencode({'api-version': '3.0', 'to': target})}"
    results = []
    for chunk in _chunks(texts):
        body = json.dumps([{"Text": text} for text in chunk]).encode()
        answer = _post(url, headers, body)
        try:
            results += [item["translations"][0]["text"] for item in answer]
        except (KeyError, IndexError, TypeError) as exc:
            raise AzureError("Azure respondió algo inesperado") from exc
    if len(results) != len(texts):
        raise AzureError("Azure respondió algo inesperado")
    return results


def _encoded(image):
    """PNG, o JPEG si pesa demasiado; con el tamaño mínimo que pide el servicio."""
    height, width = image.shape[:2]
    if height < MIN_SIDE or width < MIN_SIDE:
        image = cv2.copyMakeBorder(
            image, 0, max(0, MIN_SIDE - height), 0, max(0, MIN_SIDE - width),
            cv2.BORDER_REPLICATE)
    for extension, options in ((".png", []), (".jpg", [cv2.IMWRITE_JPEG_QUALITY, 92])):
        ok, data = cv2.imencode(extension, np.ascontiguousarray(image), options)
        if ok and len(data) <= MAX_UPLOAD:
            return data.tobytes()
    raise AzureError("la imagen es demasiado grande")


def _box(points):
    xs = [float(p.get("x", 0)) for p in points]
    ys = [float(p.get("y", 0)) for p in points]
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def parse_read(answer):
    """La respuesta de Azure en la forma de `ocr_engine.recognize`."""
    pieces, words = [], []
    try:
        for block in answer["readResult"]["blocks"]:
            for line in block["lines"]:
                pieces.append((line["text"], _box(line["boundingPolygon"])))
                words += [(word["text"], _box(word["boundingPolygon"]))
                          for word in line.get("words", [])]
    except (KeyError, TypeError, ValueError) as exc:
        raise AzureError("Azure respondió algo inesperado") from exc
    lines = ocr_engine.join_rows(pieces)
    return {"text": "\n".join(text for text, _ in lines),
            "boxes": [box for _, box in lines],
            "segments": ocr_engine.join_rows(pieces, max_gap=1.2),
            "words": words}


def read(image, config):
    endpoint = config.get("endpoint", "").rstrip("/").lower()
    if not _ENDPOINT.match(endpoint):
        raise AzureError("la dirección debe ser https://…cognitiveservices.azure.com")
    body = _encoded(image)
    reserve(config["usage"], "images", 1, config["limit"])
    headers = {"Ocp-Apim-Subscription-Key": config["key"],
               "Content-Type": "application/octet-stream"}
    return parse_read(_post(endpoint + READ_PATH, headers, body))
