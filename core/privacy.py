"""Detección de datos sensibles en el texto reconocido.

Es una ayuda, no una garantía: el OCR puede saltarse texto y hay datos sin patrón.
"""

import re

_PATTERNS = [
    re.compile(r"[\w.+-]+\s?@\s?[\w-]+(\.[\w-]+)+"),                  # correo
    re.compile(r"\b[A-Z]{2}\d{2}(\s?[A-Z0-9]{4}){3,7}(\s?[A-Z0-9]{1,3})?\b"),  # IBAN
    re.compile(r"\b(\d{1,3}\.){3}\d{1,3}\b"),                         # IPv4
    re.compile(r"\b(sk|pk|ghp|gho|xox[abp])[-_][A-Za-z0-9_-]{16,}|\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\b(contraseña|password|passwd|clave|token|api[ _-]?key|secret)"
               r"\s*[:=]\s*\S+"),
    re.compile(r"\b\d{8}[- ]?[A-HJ-NP-TV-Z]\b"),                      # DNI
]
# Una etiqueta sola: el dato está en el fragmento de su derecha.
_LABEL = re.compile(
    r"(?i)^\W*(contraseña|password|passwd|clave|token|api[ _-]?key|secret|pin)\s*:\s*$")
_NUMBER = re.compile(r"\+?\(?\d[\d\s().-]{7,}\d")
_DATE = re.compile(r"^\d{1,4}[./-]\d{1,2}[./-]\d{1,4}([\s,]+\d{1,2}([.:]\d{2})+)?$")


def is_sensitive(text):
    if any(pattern.search(text) for pattern in _PATTERNS):
        return True
    for match in _NUMBER.finditer(text):     # teléfonos y tarjetas
        value = match.group().strip()
        if 9 <= sum(c.isdigit() for c in value) <= 19 and not _DATE.match(value):
            return True
    return False


def sensitive_boxes(segments):
    """Cajas de los fragmentos con datos; se tapa el fragmento entero."""
    found = [box for text, box in segments if is_sensitive(text)]
    for text, (x, y, w, h) in segments:
        if not _LABEL.match(text):
            continue
        beside = [box for _, box in segments
                  if box[0] >= x + w and abs((box[1] + box[3] / 2) - (y + h / 2)) < h]
        if beside:
            nearest = min(beside, key=lambda box: box[0])
            if nearest not in found:
                found.append(nearest)
    return found
