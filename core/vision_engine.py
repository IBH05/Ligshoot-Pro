"""Análisis visual opcional con HuggingFace (requirements-vision.txt)."""

import importlib.util
import threading

import cv2
from PIL import Image

from config import (
    VISION_CLASSIFICATION_MODEL, VISION_CLASSIFICATION_THRESHOLD,
    VISION_DETECTION_MODEL, VISION_DETECTION_THRESHOLD,
)

_models = {}
_lock = threading.Lock()


def available():
    return all(importlib.util.find_spec(name) for name in ("torch", "transformers"))


def _pipeline(task, model):
    with _lock:
        if task not in _models:
            from transformers import pipeline
            _models[task] = pipeline(task, model=model, device=-1)
        return _models[task]


def analyze(image):
    """{"labels": [(nombre, puntuación)], "objects": [(nombre, puntuación, caja)]}."""
    pil = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    classifier = _pipeline("image-classification", VISION_CLASSIFICATION_MODEL)
    labels = [(r["label"], float(r["score"])) for r in classifier(pil, top_k=5)
              if r["score"] >= VISION_CLASSIFICATION_THRESHOLD]
    detector = _pipeline("object-detection", VISION_DETECTION_MODEL)
    objects = []
    for r in detector(pil):
        if r["score"] >= VISION_DETECTION_THRESHOLD:
            box = r["box"]
            objects.append((r["label"], float(r["score"]),
                            (box["xmin"], box["ymin"],
                             box["xmax"] - box["xmin"], box["ymax"] - box["ymin"])))
    return {"labels": labels, "objects": objects[:10]}
