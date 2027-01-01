"""Genera dist/QuickSnap/QuickSnap.exe. Uso: python build.py (requiere pyinstaller)."""

import os
import shutil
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


# Complementos de OpenVINO que no usamos (GPU, NPU y conversores): ~150 MB.
UNUSED = ("*intel_gpu*", "*intel_npu*", "openvino_auto*", "openvino_hetero*",
          "openvino_pytorch_frontend*", "openvino_tensorflow*",
          "openvino_paddle_frontend*", "openvino_jax*", "*tbbbind*debug*")


# Modelos que RapidOCR baja por defecto y no usamos.
UNUSED_MODELS = "[cl][ha]*PP-OCRv5_*.onnx"    # ch y latin; el eslavo se usa


def build_island(folder):
    """Compila la isla (Rust) y la deja junto a QuickSnap.exe."""
    cargo = shutil.which("cargo") or str(Path.home() / ".cargo" / "bin" / "cargo.exe")
    if not Path(cargo).is_file():
        print("Aviso: sin Rust instalado, el paquete va sin la isla")
        return
    subprocess.run([cargo, "build", "--release"], cwd=ROOT / "island", check=True)
    shutil.copy2(ROOT / "island" / "target" / "release" / "isla.exe", folder)


def prune_openvino(folder):
    for pattern in UNUSED:
        for path in folder.rglob(pattern):
            if path.is_file() and path.suffix in (".dll", ".bin", ".elf", ".blob"):
                path.unlink()


if __name__ == "__main__":
    from core import ocr_engine
    ocr_engine._slavic_reader()  # descarga los modelos antes de empaquetarlos

    PyInstaller.__main__.run([
        str(ROOT / "main.py"), "--name", "QuickSnap", "--noconsole", "--noconfirm",
        "--clean", "--icon", str(write_icon()), "--collect-all", "winrt",
        "--collect-all", "rapidocr", "--collect-all", "ctranslate2",
        "--collect-all", "openvino",
        "--add-data", f"{ROOT / 'core' / 'models'}{os.pathsep}core/models",
        "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"),
        "--specpath", str(ROOT / "build"),
        # Opcionales pesados: se quedan fuera del ejecutable base.
        "--exclude-module", "torch", "--exclude-module", "transformers",
        "--exclude-module", "rembg",
        "--exclude-module", "openvino_telemetry",
    ])

    prune_openvino(ROOT / "dist" / "QuickSnap" / "_internal" / "openvino")
    models = ROOT / "dist" / "QuickSnap" / "_internal" / "rapidocr" / "models"
    for path in models.glob(UNUSED_MODELS):
        path.unlink()
    build_island(ROOT / "dist" / "QuickSnap")
    exe = ROOT / "dist" / "QuickSnap" / "QuickSnap.exe"
    code = subprocess.run([str(exe), "--selftest"], timeout=90).returncode
    if code:
        raise SystemExit(f"El ejecutable no superó la autocomprobación ({code})")
    if list(models.glob(UNUSED_MODELS)):    # la prueba los volvió a descargar
        raise SystemExit("El ejecutable necesita los modelos que se quitaron")
    print(f"Listo y comprobado: {exe}")
