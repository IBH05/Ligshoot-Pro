"""
Vision Engine Module
Image classification and object detection with HuggingFace Transformers.
Lazy loaded: the rest of the app works without torch/transformers.
"""

import urllib.parse

import cv2
import numpy as np
from PIL import Image

from config import (
    DEFAULT_SEARCH_ENGINE,
    SEARCH_ENGINES,
    VISION_BOX_COLORS,
    VISION_CLASSIFICATION_MODEL,
    VISION_CLASSIFICATION_THRESHOLD,
    VISION_DETECTION_MODEL,
    VISION_DETECTION_THRESHOLD,
    VISION_MAX_CLASSIFICATIONS,
    VISION_MAX_DETECTIONS,
)


class VisionEngine:
    """Singleton wrapper around HuggingFace pipelines."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._classifier = None
            cls._instance._detector = None
            cls._instance._classifier_initialized = False
            cls._instance._detector_initialized = False
        return cls._instance

    # ------------------------------------------------------------------
    def initialize_classifier(self):
        if self._classifier_initialized and self._classifier is not None:
            return True
        try:
            from transformers import pipeline
        except ImportError:
            print("❌ transformers no instalado. "
                  "Ejecuta: pip install transformers torch torchvision")
            return False
        try:
            print("🔄 Cargando modelo de clasificación (ViT)...")
            self._classifier = pipeline(
                "image-classification",
                model=VISION_CLASSIFICATION_MODEL,
                device=-1,
            )
            self._classifier_initialized = True
            print("✅ Modelo de clasificación cargado")
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"❌ Error cargando clasificador: {exc}")
            return False

    def initialize_detector(self):
        if self._detector_initialized and self._detector is not None:
            return True
        try:
            from transformers import pipeline
        except ImportError:
            print("❌ transformers no instalado. "
                  "Ejecuta: pip install transformers torch torchvision")
            return False
        try:
            print("🔄 Cargando modelo de detección (DETR)...")
            self._detector = pipeline(
                "object-detection",
                model=VISION_DETECTION_MODEL,
                device=-1,
            )
            self._detector_initialized = True
            print("✅ Modelo de detección cargado")
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"❌ Error cargando detector: {exc}")
            return False

    # ------------------------------------------------------------------
    def classify_image(self, image):
        if not self.initialize_classifier():
            return {"success": False, "labels": [],
                    "error": "Clasificador no disponible (instala transformers, "
                             "torch y torchvision)."}
        try:
            pil = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            results = self._classifier(pil, top_k=VISION_MAX_CLASSIFICATIONS)
            labels = [
                {
                    "label": r["label"],
                    "score": float(r["score"]),
                    "percentage": f"{r['score'] * 100:.1f}%",
                }
                for r in results
                if r["score"] >= VISION_CLASSIFICATION_THRESHOLD
            ]
            return {"success": True, "labels": labels, "error": None}
        except Exception as exc:  # noqa: BLE001
            return {"success": False, "labels": [], "error": str(exc)}

    def detect_objects(self, image):
        if not self.initialize_detector():
            return {"success": False, "objects": [],
                    "error": "Detector no disponible (instala transformers, "
                             "torch y torchvision)."}
        try:
            h, w = image.shape[:2]
            pil = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
            results = self._detector(pil)
            objects = []
            for r in results:
                if r["score"] < VISION_DETECTION_THRESHOLD:
                    continue
                box = r["box"]
                x1 = max(0, min(w - 1, int(box["xmin"])))
                y1 = max(0, min(h - 1, int(box["ymin"])))
                x2 = max(0, min(w - 1, int(box["xmax"])))
                y2 = max(0, min(h - 1, int(box["ymax"])))
                if x2 <= x1 or y2 <= y1:
                    continue
                objects.append({
                    "label": r["label"],
                    "score": float(r["score"]),
                    "percentage": f"{r['score'] * 100:.1f}%",
                    "bbox": {"x1": x1, "y1": y1, "x2": x2, "y2": y2},
                })
            return {"success": True,
                    "objects": objects[:VISION_MAX_DETECTIONS], "error": None}
        except Exception as exc:  # noqa: BLE001
            return {"success": False, "objects": [], "error": str(exc)}

    def analyze_image(self, image):
        classification = self.classify_image(image)
        detection = self.detect_objects(image)
        return {
            "classification": classification,
            "detection": detection,
            "success": classification["success"] or detection["success"],
        }

    # ------------------------------------------------------------------
    def draw_detection_boxes(self, image, detection_result):
        if not detection_result.get("success") or not detection_result.get("objects"):
            return image.copy()

        result_img = image.copy()
        h, w = result_img.shape[:2]
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.6
        thickness = 2

        for i, obj in enumerate(detection_result["objects"]):
            bbox = obj["bbox"]
            x1, y1, x2, y2 = (int(bbox["x1"]), int(bbox["y1"]),
                              int(bbox["x2"]), int(bbox["y2"]))
            color = VISION_BOX_COLORS[i % len(VISION_BOX_COLORS)]
            cv2.rectangle(result_img, (x1, y1), (x2, y2), color, 3, cv2.LINE_AA)

            label = f"{obj['label']} ({obj['score']:.0%})"
            (tw, th), baseline = cv2.getTextSize(label, font, font_scale, thickness)
            lx = max(0, min(x1, w - tw - 12))
            ly = y1 - 8
            if ly - th - 6 < 0:          # label would overflow the top edge
                ly = min(h - baseline - 2, y1 + th + 10)
                cv2.rectangle(result_img, (lx, ly - th - 6),
                              (lx + tw + 10, ly + baseline), color, -1)
                cv2.putText(result_img, label, (lx + 5, ly - 4), font,
                            font_scale, (255, 255, 255), thickness, cv2.LINE_AA)
            else:
                cv2.rectangle(result_img, (lx, ly - th - 6),
                              (lx + tw + 10, ly + baseline), color, -1)
                cv2.putText(result_img, label, (lx + 5, ly), font,
                            font_scale, (255, 255, 255), thickness, cv2.LINE_AA)
        return result_img

    # ------------------------------------------------------------------
    @staticmethod
    def generate_search_queries(analysis_result, ocr_text=None):
        queries = set()
        detection = analysis_result.get("detection", {})
        if detection.get("success"):
            for obj in detection.get("objects", []):
                queries.add(obj["label"])
        classification = analysis_result.get("classification", {})
        if classification.get("success"):
            for label_info in classification.get("labels", [])[:2]:
                queries.add(label_info["label"])
        if ocr_text and len(ocr_text.split()) >= 3:
            queries.add(" ".join(ocr_text.split()[:5]))
        queries = {q.strip() for q in queries if q and len(q.strip()) > 2}
        return list(queries)[:5]

    @staticmethod
    def generate_search_urls(queries, engine=DEFAULT_SEARCH_ENGINE):
        template = SEARCH_ENGINES.get(engine, SEARCH_ENGINES["google"])
        results = []
        for query in queries:
            results.append({
                "query": query,
                "url": template.format(query=urllib.parse.quote(query)),
            })
        return results
