"""Búsqueda visual: la imagen la envía tu propio navegador a Google Lens.

No hay API oficial y los navegadores automatizados reciben un captcha, así que se
genera una página local que sube la imagen con un formulario.
"""

import base64
import logging
import os
import time
import uuid

import cv2

from core.settings import data_dir

log = logging.getLogger(__name__)
UPLOAD_URL = "https://lens.google.com/v3/upload?ep=ccm&st={stamp}"
MAX_SIDE = 1600
_PAGE = """<!doctype html><meta charset="utf-8"><title>Abriendo Google Lens…</title>
<p>Enviando la captura a Google Lens…</p>
<form id="f" method="POST" enctype="multipart/form-data" action="{url}">
<input type="file" name="encoded_image" id="i" hidden></form>
<script>
const b = atob("{data}"), a = new Uint8Array(b.length);
for (let k = 0; k < b.length; k++) a[k] = b.charCodeAt(k);
const t = new DataTransfer();
t.items.add(new File([a], "captura.png", {{type: "image/png"}}));
document.getElementById("i").files = t.files;
document.getElementById("f").submit();
</script>
"""


def _folder():
    path = data_dir() / "lens"
    path.mkdir(exist_ok=True)
    return path


def cleanup(older_than=0):
    """Borra las páginas temporales: cada una contiene una captura."""
    for page in _folder().glob("*.html"):
        try:
            # Sin plazo se borran todas: el reloj de Windows puede ver una
            # recién escrita «en el futuro».
            if older_than <= 0 or time.time() - page.stat().st_mtime >= older_than:
                page.unlink()
        except OSError:
            log.warning("No se pudo borrar %s", page)


def build_page(image):
    height, width = image.shape[:2]
    if max(height, width) > MAX_SIDE:
        scale = MAX_SIDE / max(height, width)
        image = cv2.resize(image, None, fx=scale, fy=scale,
                           interpolation=cv2.INTER_AREA)
    ok, buffer = cv2.imencode(".png", image)
    if not ok:
        raise RuntimeError("No se pudo preparar la imagen para Lens.")
    path = _folder() / f"lens_{uuid.uuid4().hex}.html"
    path.write_text(_PAGE.format(
        url=UPLOAD_URL.format(stamp=int(time.time() * 1000)),
        data=base64.b64encode(buffer.tobytes()).decode()), encoding="utf-8")
    return path


def search(image):
    """Abre el navegador predeterminado con la búsqueda de la imagen."""
    cleanup(older_than=60)
    try:
        os.startfile(str(build_page(image)))  # noqa: S606 - archivo propio
    except (OSError, AttributeError) as exc:
        raise RuntimeError("No se pudo abrir el navegador.") from exc
