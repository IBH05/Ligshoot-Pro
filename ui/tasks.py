"""Ejecuta trabajo pesado en un hilo y entrega el resultado en la interfaz."""

import logging
import threading

from PyQt6 import sip
from PyQt6.QtCore import QObject, pyqtSignal

log = logging.getLogger(__name__)
_active = set()


class _Task(QObject):
    done = pyqtSignal(object, object)


def run(owner, work, callback):
    """`callback(resultado, error)` solo se llama si `owner` sigue vivo."""
    task = _Task()
    _active.add(task)

    def deliver(result, error):
        _active.discard(task)
        if not sip.isdeleted(owner):
            callback(result, error)

    task.done.connect(deliver)

    def target():
        try:
            task.done.emit(work(), None)
        except Exception as exc:  # noqa: BLE001 - se muestra al usuario
            log.exception("Falló una tarea en segundo plano")
            task.done.emit(None, str(exc))

    threading.Thread(target=target, daemon=True).start()
