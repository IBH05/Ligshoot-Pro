"""Genera motor/dist/motor/motor.exe. Uso: python motor/empaquetar.py (requiere pyinstaller)."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

import PyInstaller.__main__  # noqa: E402

from build import UNUSED_MODELS, prune_openvino  # noqa: E402
from core import line_reader, ocr_engine  # noqa: E402

if __name__ == "__main__":
    ocr_engine._slavic_reader()  # descarga los modelos antes de empaquetarlos
    PyInstaller.__main__.run([
        str(HERE / "motor.py"), "--name", "motor", "--console", "--noconfirm",
        "--clean", "--paths", str(ROOT),
        "--collect-all", "winrt", "--collect-all", "rapidocr",
        "--collect-all", "ctranslate2", "--collect-all", "openvino",
        "--add-data", f"{ROOT / 'core' / 'models'}{os.pathsep}core/models",
        "--distpath", str(HERE / "dist"), "--workpath", str(HERE / "build"),
        "--specpath", str(HERE / "build"),
        "--exclude-module", "torch", "--exclude-module", "transformers",
        "--exclude-module", "rembg",
        "--exclude-module", "openvino_telemetry",
    ])
    internal = HERE / "dist" / "motor" / "_internal"
    prune_openvino(internal / "openvino")
    for model in (internal / "rapidocr" / "models").glob(UNUSED_MODELS):
        model.unlink()
    if not (internal / "core" / "models" / line_reader.LIGHT.name).is_file():
        raise SystemExit("Falta el lector a 8 bits en el paquete")
