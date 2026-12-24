"""
Translator Module
Free translation through deep-translator (Google Translate endpoint).
"""

import time

from config import TRANSLATION_MAX_CHUNK


class Translator:
    """Translate text/chunks with rate limiting and a small cache."""

    def __init__(self):
        self._cache = {}
        self._last_request_time = 0.0
        self._min_request_interval = 0.35
        self._cache_limit = 200

    # ------------------------------------------------------------------
    def _rate_limit(self):
        elapsed = time.time() - self._last_request_time
        if elapsed < self._min_request_interval:
            time.sleep(self._min_request_interval - elapsed)
        self._last_request_time = time.time()

    def _remember(self, key, value):
        if len(self._cache) >= self._cache_limit:
            self._cache.clear()
        self._cache[key] = value

    @staticmethod
    def _chunk_text(text, max_size=TRANSLATION_MAX_CHUNK):
        if len(text) <= max_size:
            return [text]

        chunks = []
        current = ""
        sentences = []
        sentence = ""
        for char in text:
            sentence += char
            if char in ".!?\n":
                sentences.append(sentence)
                sentence = ""
        if sentence:
            sentences.append(sentence)

        for item in sentences:
            if len(item) > max_size:
                # Hard split extremely long "sentences".
                if current:
                    chunks.append(current)
                    current = ""
                for i in range(0, len(item), max_size):
                    chunks.append(item[i:i + max_size])
            elif len(current) + len(item) > max_size:
                chunks.append(current)
                current = item
            else:
                current += item
        if current:
            chunks.append(current)
        return chunks or [text]

    # ------------------------------------------------------------------
    @staticmethod
    def _detect(text, source="en"):
        """Best-effort language detection (not available in every version)."""
        try:
            from deep_translator import GoogleTranslator
            translator = GoogleTranslator(source="auto", target="en")
            detect = getattr(translator, "detect", None)
            if callable(detect):
                detected = detect(text)
                if isinstance(detected, list):
                    detected = detected[0] if detected else None
                return detected or None
        except Exception:  # noqa: BLE001 - detection is optional
            pass
        return None

    def translate(self, text, source="auto", target="es"):
        if not text or not text.strip():
            return {"success": True, "translated": "", "detected_lang": None,
                    "error": None}
        if source == target and source != "auto":
            return {"success": True, "translated": text,
                    "detected_lang": source, "error": None}

        cache_key = (text, source, target)
        if cache_key in self._cache:
            return self._cache[cache_key]

        try:
            from deep_translator import GoogleTranslator

            detected_lang = None
            if source == "auto":
                detected_lang = self._detect(text)
                if detected_lang:
                    source = detected_lang

            parts = []
            for chunk in self._chunk_text(text):
                self._rate_limit()
                parts.append(GoogleTranslator(source=source, target=target)
                             .translate(chunk))
            result = {
                "success": True,
                "translated": "".join(parts),
                "detected_lang": detected_lang,
                "error": None,
            }
            self._remember(cache_key, result)
            return result
        except ImportError:
            return {
                "success": False, "translated": "", "detected_lang": None,
                "error": "deep-translator no instalado. "
                         "Ejecuta: pip install deep-translator",
            }
        except Exception as exc:  # noqa: BLE001
            message = str(exc)
            if "429" in message or "Too Many Requests" in message:
                message = "Demasiadas solicitudes. Espera unos segundos."
            elif "connection" in message.lower() or "network" in message.lower():
                message = "Error de conexión. Verifica tu internet."
            return {"success": False, "translated": "", "detected_lang": None,
                    "error": message}

    def translate_list(self, texts, source="auto", target="es"):
        if not texts:
            return {"success": True, "translations": [], "detected_lang": None,
                    "error": None}

        try:
            from deep_translator import GoogleTranslator

            detected_lang = None
            if source == "auto":
                sample = next((t for t in texts if t.strip()), "")
                if sample:
                    detected_lang = self._detect(sample)
                    if detected_lang:
                        source = detected_lang

            translations = []
            for text in texts:
                if not text.strip():
                    translations.append("")
                    continue
                self._rate_limit()
                translations.append(
                    GoogleTranslator(source=source, target=target).translate(text))

            return {"success": True, "translations": translations,
                    "detected_lang": detected_lang, "error": None}
        except ImportError:
            return {"success": False, "translations": [], "detected_lang": None,
                    "error": "deep-translator no instalado. "
                             "Ejecuta: pip install deep-translator"}
        except Exception as exc:  # noqa: BLE001
            return {"success": False, "translations": [], "detected_lang": None,
                    "error": str(exc)}

    def clear_cache(self):
        self._cache.clear()
