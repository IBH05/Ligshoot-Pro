"""Cuánta memoria usa el motor tras cada paso (Windows).

Uso: python motor/medir.py ruta/a/motor.exe   (o: python motor/motor.py)
"""

import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes

import cv2
import numpy as np


class Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "peak_working", "working", "peak_paged", "paged", "peak_nonpaged",
            "nonpaged", "pagefile", "peak_pagefile", "private")]


def memory(process):
    """(privada ahora, máxima) en MB."""
    counters = Counters(cb=ctypes.sizeof(Counters))
    query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    query.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    if not query(int(process._handle), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return counters.private >> 20, counters.peak_pagefile >> 20


def picture(width, height):
    """Una captura llena de frases en inglés, en RGBA."""
    image = np.full((height, width, 4), 255, np.uint8)
    for row, y in enumerate(range(40, height - 10, 44)):
        for x in range(20, width - 420, 460):
            cv2.putText(image, f"The garden looks nice {row}", (x, y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 0, 255), 2)
    return image.tobytes()


def main():
    motor = subprocess.Popen(sys.argv[1:], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=None if os.environ.get("CT2_VERBOSE") else subprocess.DEVNULL)
    print(f"dato  procesador: {os.environ.get('PROCESSOR_IDENTIFIER', '?')}", flush=True)

    def ask(request, payload=b""):
        motor.stdin.write(json.dumps({**request, "bytes": len(payload)}).encode() + b"\n")
        motor.stdin.write(payload)
        motor.stdin.flush()
        response = json.loads(motor.stdout.readline())
        motor.stdout.read(response["bytes"])
        return response

    def step(label, request, payload=b""):
        start = time.monotonic()
        response = ask(request, payload)
        private, peak = memory(motor)
        note = "" if response["ok"] else f"  ERROR {response['error']}"
        print(f"dato  {label:<34} {private:>5} MB  máx {peak:>5} MB  "
              f"{time.monotonic() - start:5.1f} s{note}", flush=True)
        return response

    def read(label, width, height, command="ocr", images=1, **extra):
        step(label, {"cmd": command, "width": width, "height": height, **extra},
             picture(width, height) * images)

    step("arrancado", {"cmd": "ping"})
    read("OCR 600×120", 600, 120)
    read("OCR 1280×720", 1280, 720)
    read("OCR 1920×1080", 1920, 1080)
    read("OCR 3840×2160", 3840, 2160)
    for index in range(12):             # tamaños distintos: ¿crece sin parar?
        read(f"OCR tamaño nuevo {index + 1}", 700 + 97 * index, 300 + 53 * index)
    step("descargar el modelo", {"cmd": "download", "target": "es"})
    while ask({"cmd": "status"})["target"]:
        time.sleep(1)
    step("tras descargar", {"cmd": "status"})
    # La lectura sola, para no achacársela luego al traductor.
    read("OCR 600×120 otra vez", 600, 120)
    for width, height in ((600, 120), (1280, 720), (1920, 1080), (600, 120)):
        read(f"traducir sin internet {width}×{height}", width, height,
             "translate", images=2, target="es", offline=True)
    time.sleep(10)
    step("10 s en reposo", {"cmd": "ping"})
    motor.stdin.close()
    motor.wait(30)


if __name__ == "__main__":
    main()
