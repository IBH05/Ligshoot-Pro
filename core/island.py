"""La isla dinámica (island/, en Rust): QuickSnap la arranca y la cierra."""

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parent.parent


def executable():
    """isla.exe junto al programa empaquetado, o la compilada en el proyecto."""
    if sys.platform != "win32":
        return None
    path = (Path(sys.executable).parent / "isla.exe" if getattr(sys, "frozen", False)
            else ROOT / "island" / "target" / "release" / "isla.exe")
    return path if path.is_file() else None


class Island:
    def __init__(self, pipe):
        self.pipe = pipe        # canal por el que la isla nos habla
        self.process = None

    def running(self):
        return self.process is not None and self.process.poll() is None

    def set_enabled(self, enabled):
        if not enabled:
            self.stop()
        elif not self.running():
            exe = executable()
            if exe is None:
                log.info("No está isla.exe: se sigue sin la isla")
                return
            try:
                self.process = subprocess.Popen(
                    [str(exe), "--host", str(os.getpid()), "--pipe", self.pipe])
            except OSError:
                log.exception("No se pudo abrir la isla")

    def stop(self):
        process, self.process = self.process, None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(2)
        except subprocess.TimeoutExpired:
            log.warning("La isla no se cerró a tiempo")
