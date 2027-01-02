"""Genera core/models/idiomas.json: qué archivos descarga la traducción rápida.

    python tools/idiomas_catalogo.py

Son los modelos de Firefox Translations (Mozilla, licencia MPL 2.0). De cada par
de idiomas apunta la dirección, el tamaño y la huella SHA-256 de cada archivo, ya
descomprimido. Mozilla cambia las direcciones al publicar modelos nuevos: las de
aquí siguen sirviendo, y repetirlo los actualiza.
"""

import hashlib
import json
import sys
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUCKET = "https://storage.googleapis.com/moz-fx-translations-data--303e-prod-translations-data"
# Los que sabe leer el lector. Al japonés y al chino no se traduce: esos modelos
# llevan dos vocabularios y core/marian.py solo abre los de uno.
LANGUAGES = ("es", "fr", "de", "it", "pt", "ca", "gl", "eu", "nl", "pl", "ro", "sv", "da", "no",
             "fi", "cs", "hu", "tr", "ru", "uk", "ja", "zh")


def measure(path):
    """(tamaño de la descarga, huella del contenido)."""
    digest, unpack, size = hashlib.sha256(), zlib.decompressobj(31), 0
    with urllib.request.urlopen(f"{BUCKET}/{path}", timeout=60) as response:
        while block := response.read(1 << 20):
            size += len(block)
            digest.update(unpack.decompress(block))
    digest.update(unpack.flush())
    return size, digest.hexdigest()


def entry(pair, options):
    # «base-memory»: la mitad de grande que «base» y mide lo mismo. Donde no la
    # hay, «tiny».
    ready = {o["architecture"]: o for o in options if (o["releaseStatus"] or "").startswith("Release")}
    chosen = ready.get("base-memory") or ready["tiny"]
    files = {}
    for kind in ("model", "vocab"):
        known = chosen["files"][kind]
        size, digest = measure(known["path"])
        if known.get("uncompressedHash", digest) != digest:
            raise SystemExit(f"{pair}: la huella de {kind} no es la que dice Mozilla")
        files[kind] = {"path": known["path"], "size": size, "sha256": digest}
    print(f"{pair}: {chosen['architecture']}, {sum(f['size'] for f in files.values()) / 1e6:.0f} MB", flush=True)
    return pair, files


def main():
    with urllib.request.urlopen(f"{BUCKET}/db/models.json", timeout=60) as response:
        known = json.load(response)["models"]
    pairs = [pair for code in LANGUAGES for pair in (f"{code}-en", f"en-{code}")
             if pair not in ("en-ja", "en-zh")]
    with ThreadPoolExecutor(6) as pool:
        found = dict(pool.map(lambda pair: entry(pair, known[pair]), pairs))
    path = ROOT / "core" / "models" / "idiomas.json"
    path.write_text(json.dumps({"url": BUCKET, "pairs": found}, indent=1) + "\n", encoding="utf-8")
    print(f"{path}: {len(found)} pares")


if __name__ == "__main__":
    sys.exit(main())
