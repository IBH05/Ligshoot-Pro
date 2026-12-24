"""
OCR Engine Module
Text recognition with PaddleOCR (lazy loaded: the app works without it).
"""

import cv2

from config import (
    DEFAULT_OCR_LANG,
    OCR_BOX_COLOR,
    OCR_CONFIDENCE_THRESHOLD,
)


class OCREngine:
    """Singleton wrapper around PaddleOCR."""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._ocr = None
            cls._instance.current_lang = DEFAULT_OCR_LANG
            cls._instance._initialized = False
        return cls._instance

    # ------------------------------------------------------------------
    def initialize(self, lang=None):
        if lang:
            self.current_lang = lang
        if self._initialized and self._ocr is not None:
            return True

        try:
            from paddleocr import PaddleOCR
        except ImportError:
            print("❌ PaddleOCR no está instalado. "
                  "Ejecuta: pip install paddlepaddle paddleocr")
            return False

        print(f"🔄 Inicializando PaddleOCR (idioma: {self.current_lang})...")
        try:
            self._ocr = PaddleOCR(
                use_angle_cls=True,
                lang=self.current_lang,
                show_log=False,
                use_gpu=False,
            )
        except TypeError:
            # Newer PaddleOCR releases renamed/removed some arguments.
            try:
                self._ocr = PaddleOCR(use_angle_cls=True, lang=self.current_lang)
            except Exception as exc:  # noqa: BLE001
                print(f"❌ Error al inicializar PaddleOCR: {exc}")
                self._ocr = None
                return False
        except Exception as exc:  # noqa: BLE001
            print(f"❌ Error al inicializar PaddleOCR: {exc}")
            self._ocr = None
            return False

        self._initialized = True
        print("✅ PaddleOCR inicializado correctamente")
        return True

    def is_initialized(self):
        return self._initialized and self._ocr is not None

    # ------------------------------------------------------------------
    def recognize_text(self, image, region=None):
        if not self.is_initialized() and not self.initialize():
            return {
                "success": False,
                "texts": [],
                "full_text": "",
                "error": "OCR no disponible: instala paddlepaddle y paddleocr.",
            }

        try:
            offset_x = offset_y = 0
            work_image = image
            if region:
                h, w = image.shape[:2]
                x1, y1, x2, y2 = region
                x1, x2 = sorted((max(0, int(x1)), min(w, int(x2))))
                y1, y2 = sorted((max(0, int(y1)), min(h, int(y2))))
                if x2 <= x1 or y2 <= y1:
                    return {"success": False, "texts": [], "full_text": "",
                            "error": "Región OCR inválida."}
                offset_x, offset_y = x1, y1
                work_image = image[y1:y2, x1:x2].copy()

            import inspect
            kwargs = {}
            if "cls" in inspect.signature(self._ocr.ocr).parameters:
                kwargs["cls"] = True

            img_rgb = cv2.cvtColor(work_image, cv2.COLOR_BGR2RGB)
            result = self._ocr.ocr(img_rgb, **kwargs)

            texts = []
            lines = []
            page = result[0] if result else None
            if page:
                for line in page:
                    bbox, (text, confidence) = line[0], line[1]
                    if confidence >= OCR_CONFIDENCE_THRESHOLD and text.strip():
                        texts.append({
                            "text": text,
                            "confidence": float(confidence),
                            "bbox": bbox,
                            "region_offset": (offset_x, offset_y),
                        })
                        lines.append(text)

            return {
                "success": True,
                "texts": texts,
                "full_text": "\n".join(lines),
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001
            return {"success": False, "texts": [], "full_text": "",
                    "error": str(exc)}

    # ------------------------------------------------------------------
    def draw_text_boxes(self, image, ocr_result):
        if not ocr_result.get("success") or not ocr_result.get("texts"):
            return image.copy()

        result_img = image.copy()
        h, w = result_img.shape[:2]
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.5
        thickness = 1

        for item in ocr_result["texts"]:
            offset_x, offset_y = item.get("region_offset", (0, 0))
            points = np.array(
                [[int(p[0] + offset_x), int(p[1] + offset_y)] for p in item["bbox"]],
                dtype=np.int32,
            )
            cv2.polylines(result_img, [points], True, OCR_BOX_COLOR, 2, cv2.LINE_AA)

            label = f"{item['text']} ({item['confidence']:.0%})"
            (text_width, text_height), baseline = cv2.getTextSize(
                label, font, font_scale, thickness)
            label_x = int(points[0][0])
            label_y = int(points[0][1]) - 6
            # Keep the label inside the image bounds.
            label_x = max(0, min(label_x, w - text_width - 4))
            label_y = max(text_height + 4, min(label_y, h - baseline - 2))
            cv2.rectangle(
                result_img,
                (label_x, label_y - text_height - 4),
                (label_x + text_width + 4, label_y + baseline),
                OCR_BOX_COLOR, -1,
            )
            cv2.putText(result_img, label, (label_x + 2, label_y),
                        font, font_scale, (0, 0, 0), thickness, cv2.LINE_AA)
        return result_img

    # ------------------------------------------------------------------
    def change_language(self, lang):
        if lang and lang != self.current_lang:
            self.current_lang = lang
            self._initialized = False
            self._ocr = None
            print(f"🌐 Idioma OCR cambiado a: {lang}")
