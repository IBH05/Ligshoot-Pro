"""Cortar a medias un trabajo largo que ya no hace falta.

Quien atiende las peticiones llama a `listen` con su aviso; los trabajos largos
llaman a `check` de vez en cuando. Vale solo para ese hilo: una descarga o un
ajuste en otro hilo no se cortan.
"""

import threading

_here = threading.local()


class Stopped(Exception):
    """Se canceló. No es un fallo: nada debe intentarlo por otro camino."""


def listen(event):
    _here.event = event


def check():
    event = getattr(_here, "event", None)
    if event is not None and event.is_set():
        raise Stopped("Cancelado")
