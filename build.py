"""Genera dist/QuickSnap/QuickSnap.exe. Uso: python build.py (requiere pyinstaller)."""

import os
import subprocess
from pathlib import Path

import PyInstaller.__main__
from PyQt6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parent


def write_icon():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    from ui.icons import app_icon
    target = ROOT / "build" / "quicksnap.ico"
    target.parent.mkdir(exist_ok=True)
    if not app_icon().pixmap(256, 256).save(str(target), "ICO"):
        raise SystemExit("No se pudo crear el icono")
    return target


if __name__ == "__main__":
    PyInstaller.__main__.run([
        str(ROOT / "main.py"), "--name", "QuickSnap", "--noconsole", "--noconfirm",
        "--clean", "--icon", str(write_icon()), "--collect-all", "winrt",
        "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
        # Opcionales pesados: se quedan fuera del ejecutable base.
        "--exclude-module", "torch", "--exclude-module", "transformers",
        "--exclude-module", "rembg", "--exclude-module", "onnxruntime",
    ])

    exe = ROOT / "dist" / "QuickSnap" / "QuickSnap.exe"
    code = subprocess.run([str(exe), "--selftest"], timeout=90).returncode
    if code:
        raise SystemExit(f"El ejecutable no superó la autocomprobación ({code})")
    print(f"Listo y comprobado: {exe}")
