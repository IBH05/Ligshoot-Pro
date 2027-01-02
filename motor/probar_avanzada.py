"""La traducción avanzada de punta a punta (Windows): descargar, ajustar,
traducir una captura sin internet y comprobar que no queda nada abierto.

Uso: python motor/probar_avanzada.py ruta/a/motor.exe
     python motor/probar_avanzada.py ligero     (el modelo de los equipos con poca memoria)
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import cv2
import numpy as np

LIGHT = """import sys; sys.path[:0] = ["motor", "."]
from core import advanced_translation as a
a.size_for = lambda _: "ligero"
import motor; motor.main()"""
TEXTS = ["The weather is very nice today and the garden looks beautiful.",
         "The patient was discharged after his condition improved.",
         "Your free trial ends tomorrow. Upgrade to keep your data.",
         "He finally got the hang of it after a couple of tries."]


LONG = [f"The {thing} number {i} could not be delivered because nobody was at home on {day}."
        for i, (thing, day) in enumerate([(t, d) for t in ("package", "letter", "invoice", "parcel", "contract")
                                          for d in ("Monday", "Tuesday", "Friday", "Sunday")], 1)]


SCREEN = [f"{start} {end}" for start in (
    "Before you leave the office, please", "If the alarm rings at night,", "When the guests arrive,",
    "As soon as the rain stops,", "To keep your account safe,")
    for end in ("turn off every light on the second floor.", "call the number written on the door.",
                "write your name in the blue notebook.", "ask the neighbours for the spare key.")]


def picture(texts):
    image = np.full((20 + 100 * len(texts), 1400, 4), 255, np.uint8)
    for row, text in enumerate(texts):
        cv2.putText(image, text, (30, 60 + row * 100), cv2.FONT_HERSHEY_SIMPLEX, 0.9,
                    (0, 0, 0, 255), 2, cv2.LINE_AA)
    return image


def servers():
    found = subprocess.run(["tasklist", "/FI", "IMAGENAME eq llama-server.exe"],
                           capture_output=True, text=True, errors="replace").stdout
    return found.count("llama-server.exe")


def check(ok, what):
    print(("ok    " if ok else "FALLA ") + what, flush=True)
    if not ok:
        sys.exit(1)


def main():
    command = [sys.executable, "-c", LIGHT] if sys.argv[1] == "ligero" else sys.argv[1:]
    data = tempfile.mkdtemp()
    environment = {**os.environ, "QUICKSNAP_DATA_DIR": data}

    def start():
        return subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=environment)

    partials, usable = [], []

    def send(request, payload=b""):
        motor.stdin.write(json.dumps({**request, "bytes": len(payload)}).encode() + b"\n" + payload)
        motor.stdin.flush()

    def ask(request, payload=b"", arrived=lambda: None):
        send(request, payload)
        partials.clear()
        usable.clear()
        while True:
            response = json.loads(motor.stdout.readline())
            motor.stdout.read(response["bytes"])
            if not response.get("partial"):
                return response
            partials.append((time.monotonic(), response["done"], response["total"]))
            if response["usable"]:
                usable.append((time.monotonic(), [line["text"] for line in response["lines"]]))
            arrived()

    image = picture(TEXTS)
    height, width = image.shape[:2]

    def translate(label, target="es", advanced="always"):
        begun = time.monotonic()
        answer = ask({"cmd": "translate", "width": width, "height": height, "target": target,
                      "offline": True, "advanced": advanced, "progress": True}, image.tobytes() * 2)
        print(f"dato  {label}: {time.monotonic() - begun:.1f} s · aviso: {answer.get('notice')!r}")
        print("dato  avances:", ", ".join(f"{done} de {total} a los {at - begun:.1f} s"
                                          for at, done, total in partials) or "ninguno")
        check(answer["ok"], f"{label}: {answer.get('error', 'responde')}")
        return " ".join(line["text"] for line in answer["lines"])

    motor = start()
    begun = time.monotonic()
    check(ask({"cmd": "download", "target": "advanced"})["ok"], "empieza la descarga")
    while (state := ask({"cmd": "status"}))["target"]:
        time.sleep(1)
    print(f"dato  descargar y ajustar: {time.monotonic() - begun:.0f} s · {state['advanced']}")
    check(state["advanced"]["installed"] and not state["error"], f"instalada {state['error']}")

    text = translate("primera traducción")
    print("     ", text)
    # Sin la rápida descargada ni internet, solo puede haberla hecho el modelo.
    check(all(word in text.lower() for word in ("jardín", "paciente", "datos")), "traduce sin internet")
    translate("otro idioma, con el modelo ya abierto", "fr")
    check(partials, "va enseñando los párrafos")
    translate("automático", "it", "auto")
    check(servers() == 1, "un solo servidor abierto")

    # Cancelar con mucho texto: al llegar el primer párrafo ya no se quiere el resto.
    page, asked = picture(LONG), []

    def cancel():
        if not asked:
            asked.append(time.monotonic())
            send({"cmd": "cancel", "id": "larga"})

    answer = ask({"cmd": "translate", "id": "larga", "width": page.shape[1], "height": page.shape[0],
                  "target": "es", "offline": True, "advanced": "always", "progress": True},
                 page.tobytes() * 2, cancel)
    took = time.monotonic() - asked[0] if asked else -1
    print(f"dato  cancelar: {took:.1f} s · {answer}")
    check(answer.get("stopped") and 0 <= took < 2, "cancelar responde enseguida")
    translate("justo después de cancelar", "de")
    check(servers() == 1, "el modelo sigue abierto")

    # Con la rápida descargada se ve primero ella, y luego se mejora en su sitio.
    check(ask({"cmd": "download", "target": "es"})["ok"], "empieza la descarga de la rápida")
    while (state := ask({"cmd": "status"}))["target"]:
        time.sleep(1)
    check(any(each["code"] == "es" and each["installed"] for each in state["languages"]), f"la rápida está descargada {state['error']}")
    page = picture(SCREEN)
    for turn in ("recién descargada", "con todo abierto"):
        if turn == "con todo abierto":
            page = picture([text.replace(" the ", " that ") for text in SCREEN])
        begun = time.monotonic()
        answer = ask({"cmd": "translate", "width": page.shape[1], "height": page.shape[0], "target": "es",
                      "offline": True, "advanced": "auto", "progress": True}, page.tobytes() * 2)
        total = time.monotonic() - begun
        final = [line["text"] for line in answer.get("lines", [])]
        check(answer["ok"] and usable, f"la rápida llega antes {answer.get('error', '')}")
        same = sum(line in usable[0][1] for line in final)
        print(f"dato  {len(SCREEN)} párrafos, {turn}: la rápida a los {usable[0][0] - begun:.1f} s, mejorada a los "
              f"{total:.1f} s · {len(usable)} avances · {len(final) - same} de {len(final)} renglones cambian · "
              f"aviso: {answer.get('notice')!r}")
        check(len(usable[0][1]) >= len(SCREEN) and not answer["notice"], "la primera ya está entera")

    motor.kill()            # como hace la app al cerrarlo por inactividad
    motor.wait()
    time.sleep(2)
    check(servers() == 0, "al matar el motor se cierra también el servidor")

    motor = start()
    translate("tras reabrir el motor")
    check(ask({"cmd": "remove"})["ok"], "se puede quitar")
    check(servers() == 0 and not (Path(data) / "models" / "hy_mt3").exists(), "quitarla libera el disco")
    motor.stdin.close()
    motor.wait(30)


if __name__ == "__main__":
    main()
