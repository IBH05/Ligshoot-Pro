"""¿Se traducen bien los términos de informática? Con los dos traductores del equipo.

    python tools/vocabulario_bench.py rapida            # OPUS-MT
    python tools/vocabulario_bench.py avanzada          # Hy-MT3 (Windows)
    python tools/vocabulario_bench.py frases "..."      # OPUS-MT tal cual, una por renglón

Cada caso dice qué debe aparecer en la traducción; no importa el resto. Las
reglas de `core/vocabulary.py` se ajustan mirando AJUSTE. RESERVA se escribió
antes que ellas y solo sirve para comprobarlas. En las dos hay trampas: frases
corrientes con las mismas palabras.
"""

import os
import re
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QUICKSNAP_DATA_DIR", str(Path(tempfile.gettempdir()) / "vocabulario"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import advanced_translation, offline_translation  # noqa: E402

try:
    from core import vocabulary
except ImportError:
    vocabulary = None

# (original, lo que debe decir la traducción)
AJUSTE = [
    ("Push your changes before the next build.", r"\b(sub[eai]|envía|push)\w*.*(compilación|build)"),
    ("Merge conflict: resolve it and commit again.", r"conflicto.*(commit|confirm)"),
    ("Commit your changes before switching branches.", r"(commit|confirm).*\bramas?\b"),
    ("Your branch is 3 commits ahead of main.", r"\brama\b.*(commits|confirmaciones)"),
    ("Pull the latest changes from the remote repository.", r"^(descarg|obt|tra[ei]|baja|haz pull|extra[ei])"),
    ("Merge this branch into main.", r"(fusion|combina|integra|un[ei]).*\brama\b"),
    ("The build failed with 2 errors.", r"(compilación|build) "),
    ("Build failed: missing dependency.", r"(compila|build)"),
    ("This release fixes a crash on startup.", r"versión.*(cierre|bloqueo|fallo|error)"),
    ("The app crashed while saving the file.", r"(se cerró|cierre|bloque|falló|dejó de funcionar)"),
    ("Fixed a bug that made the window flicker.", r"\berror\b|\bfallo\b"),
    ("Fork this repository to start contributing.", r"bifurca|fork|copia"),
    ("Check the logs for more details.", r"registros?\b|\blogs?\b"),
    ("Update your graphics driver to the latest version.", r"controlador|\bdriver"),
    ("Port 8080 is already in use.", r"\bpuerto 8080"),
    ("Run the tests before opening a pull request.", r"ejecut.*(pull request|solicitud)"),
    ("Kill the process and restart the server.", r"(finaliza|mata|termina|det[ée]n|cierra)\w* el proceso"),
    ("Open the link in a new tab.", r"pestaña"),
    ("Reply in thread", r"\bhilo"),
    ("Toggle dark mode", r"(altern|activ|cambi)\w*.*modo oscuro"),
    ("Save this message as a draft.", r"borrador"),
    ("You're muted. Click the mic to speak.", r"silenciad"),
    ("Enter your API key to continue.", r"(clave|llave) (de )?(la )?API"),
    ("Roll back the last release.", r"(revierte|revertir|deshac|vuelve|deshaz)\w*.*versión"),
    ("Deploy the new version to production.", r"(despl[ie]|implement|public)\w*.*producción"),
    ("The script runs every night.", r"\bscript\b.*(ejecuta|funciona|corre)"),
    ("Clear the cache and reload the page.", r"(borra|limpi|vací|elimin)\w*.*caché.*(recarga|vuelve a cargar|actualiza)"),
    ("Checkout the develop branch.", r"(cambi[ae]|ve|pas[ae]|checkout|extra[ei])\w*.*\brama\b"),
    ("Out of memory: the process was terminated.", r"(sin memoria|memoria (insuficiente|agotada)|falta de memoria)"),
    ("Drag and drop your files here.", r"arrastra y (suelta|coloca)"),
    # Trampas
    ("He pushed the door and went in.", r"empujó"),
    ("They want to build a new hospital.", r"constr"),
    ("The company will release its results on Monday.", r"(publicará|dará a conocer|divulgará|presentará|anunciará)"),
    ("She was afraid to commit to the relationship.", r"compromet"),
    ("The bank has a new branch in Madrid.", r"(sucursal|oficina)"),
    ("The car crashed into a wall.", r"(chocó|estrelló)"),
    ("The driver stopped at the red light.", r"conductor"),
    ("He threw another log on the fire.", r"(tronco|leño)"),
    ("The thread of the needle broke.", r"\bhilo"),
    ("Pull the handle to open the door.", r"(tir[ae]|jal[ae])"),
]
RESERVA = [
    ("I forgot to push my last commit.", r"(subir|enviar|push).*(commit|confirmación)"),
    ("Write a clear commit message.", r"mensaje (de )?(commit|confirmación)"),
    ("The nightly build is broken again.", r"(compilación|build)"),
    ("Delete the branch after merging.", r"\brama\b.*fusion|\brama\b.*combin"),
    ("The next release will support dark mode.", r"versión.*modo oscuro"),
    ("The game keeps crashing when I open the map.", r"(cerr|cierr|bloque|fall|cuelga)"),
    ("We found a bug in the payment page.", r"\b(error|fallo)\b"),
    ("See the log file for the full error.", r"archivo de registro|\blog\b"),
    ("Download the printer driver from our website.", r"controlador|\bdriver"),
    ("Close all tabs", r"pestañas"),
    ("This thread has been locked by the moderators.", r"\bhilo"),
    ("All tests passed.", r"prueba|test"),
    ("Run this command as administrator.", r"ejecut"),
    ("Create a pull request to propose your changes.", r"pull request|solicitud de (cambios|incorporación)"),
    ("The server is down for maintenance.", r"(caído|fuera de servicio|inactivo|no está disponible|desconectado|mantenimiento)"),
    ("Generate a new access token.", r"\btoken\b"),
    ("Revert this commit", r"(revert|deshac|reviert)\w*.*(commit|confirmación)"),
    ("Unmute yourself to speak.", r"(activa|quita|desactiva|reactiva)\w*.*(micrófono|silenci|sonido|audio)"),
    ("Your session expired. Please log in again.", r"sesión.*inicia"),
    ("The package could not be installed because of a version conflict.", r"paquete.*conflicto"),
    # Trampas
    ("He is committed to helping others.", r"compromet"),
    ("Push the red button in case of emergency.", r"(puls|presion|oprim|aprie)"),
    ("The prisoner was released yesterday.", r"(liberad|puesto en libertad|en libertad|soltad)"),
    ("Birds build their nests in spring.", r"(constru|hacen)"),
    ("The stock market crashed in 1929.", r"(desplom|derrumb|colaps|hund|quebr|cayó)"),
    ("My taxi driver was very kind.", r"(conductor|taxista|chofer|chófer)"),
    ("There was a bug on the kitchen floor.", r"(bicho|insecto)"),
    ("Two cars merged onto the highway.", r"(incorpor|uni|fusion|entr|confluy)"),
    ("The patient passed all the tests.", r"(pruebas|exámenes|análisis)"),
    ("A branch fell on the roof during the storm.", r"\brama\b"),
]


def show(name, cases, found, seconds):
    good = 0
    for (text, wanted), result in zip(cases, found):
        right = bool(re.search(wanted, result or "", re.IGNORECASE))
        good += right
        print(f"   {'bien' if right else 'MAL '}  {text}\n         -> {result}")
    print(f"== {name}: {good} de {len(cases)} en {seconds:.1f} s", flush=True)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    kind, *rest = sys.argv[1:] or ["rapida"]
    if kind == "avanzada":
        advanced_translation.download()

        def translate(texts):
            advanced_translation._cache.clear()
            return advanced_translation.translate(texts, "es", 300)
    else:
        if not offline_translation.installed("es"):
            offline_translation.download("es")

        def translate(texts):
            offline_translation._memory.clear()
            return [offline_translation.translate(text, "es") for text in texts]
    if kind == "frases":
        for text in filter(None, map(str.strip, "\n".join(rest).split("\n"))):
            print(f"   {text}\n         -> {translate([text])[0]}")
        return
    for known in (False, True):
        if known and not vocabulary:
            break
        if vocabulary:
            vocabulary.enabled = known
        label = "con vocabulario" if known else "sin vocabulario"
        for name, cases in (("ajuste", AJUSTE), ("reserva", RESERVA)):
            start = time.perf_counter()
            found = translate([text for text, _ in cases])
            show(f"{kind}, {label}, {name}", cases, found, time.perf_counter() - start)
    advanced_translation.close()


if __name__ == "__main__":
    main()
