"""Traducción con deep-translator (envía el texto a Google Translate)."""

from config import TRANSLATION_MAX_CHUNK


def chunk_text(text, max_size=TRANSLATION_MAX_CHUNK):
    """Parte por líneas; una línea demasiado larga se corta por tamaño."""
    chunks, current = [], ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > max_size and current:
            chunks.append(current)
            current = ""
        while len(line) > max_size:
            chunks.append(line[:max_size])
            line = line[max_size:]
        current += line
    if current:
        chunks.append(current)
    return chunks


def translate(text, target="es"):
    """Traduce conservando los saltos de línea. Lanza RuntimeError legible."""
    if not text.strip():
        return ""
    try:
        from deep_translator import GoogleTranslator
    except ImportError as exc:
        raise RuntimeError(
            "Falta deep-translator. Instala: pip install -r requirements.txt") from exc
    try:
        translator = GoogleTranslator(source="auto", target=target)
        parts = []
        for chunk in chunk_text(text):
            result = translator.translate(chunk.strip("\n")) or ""
            parts.append(result + ("\n" if chunk.endswith("\n") else ""))
        return "".join(parts)
    except Exception as exc:  # noqa: BLE001 - la librería lanza tipos variados
        if type(exc).__name__ == "TooManyRequests":
            raise RuntimeError(
                "Google está limitando las traducciones; inténtalo más tarde.") from exc
        raise RuntimeError("No se pudo traducir. Revisa tu conexión.") from exc
