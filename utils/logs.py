"""Registro a archivo rotativo y captura de excepciones no controladas."""

import logging
import sys
from logging.handlers import RotatingFileHandler

from core.settings import data_dir


def setup_logging():
    handlers = [RotatingFileHandler(data_dir() / "quicksnap.log", maxBytes=512_000,
                                    backupCount=2, encoding="utf-8")]
    if sys.stderr is not None:  # con pythonw / .exe no hay consola
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO, handlers=handlers,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    def excepthook(kind, value, trace):
        logging.getLogger("quicksnap").critical(
            "Error no controlado", exc_info=(kind, value, trace))

    sys.excepthook = excepthook
