"""Banco difícil de traducción: frases hechas, contexto, técnica y más idiomas.

    python tools/translation_dificil.py actual                # la rápida, sin internet
    python tools/translation_dificil.py online                # el servicio gratuito
    python tools/translation_dificil.py llama SERVIDOR MODELO # llama-server y un .gguf

Puntúa con chrF frente a una sola referencia: compara motores entre sí. Una
traducción buena con otras palabras pierde puntos, así que hay que leerlas.
"""

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from translation_bench import chrf  # noqa: E402

# (de, a, original, referencia)
CASES = [
    ("en", "es", "It's not rocket science, just give it a shot.", "No es tan difícil, solo inténtalo."),
    ("en", "es", "He finally got the hang of it after a couple of tries.", "Por fin le cogió el truco después de un par de intentos."),
    ("en", "es", "I'm running late, can you cover for me?", "Voy tarde, ¿puedes cubrirme?"),
    ("en", "es", "The build is broken again. Who pushed to main?", "La compilación está rota otra vez. ¿Quién subió cambios a main?"),
    ("en", "es", "Roll back the last release and clear the cache.", "Revierte la última versión y borra la caché."),
    ("en", "es", "The bank raised its interest rates for the third time this year.", "El banco subió los tipos de interés por tercera vez este año."),
    ("en", "es", "We sat on the bank of the river and watched the boats.", "Nos sentamos en la orilla del río y miramos los barcos."),
    ("en", "es", "Turn off the light before you leave, will you?", "Apaga la luz antes de irte, ¿quieres?"),
    ("en", "es", "The patient was discharged after his condition improved.", "El paciente fue dado de alta después de que mejorara su estado."),
    ("en", "es", "Your free trial ends tomorrow. Upgrade to keep your data.", "Tu prueba gratuita termina mañana. Mejora tu plan para conservar tus datos."),
    ("en", "es", "Hold down the left mouse button and drag to select an area.", "Mantén pulsado el botón izquierdo del ratón y arrastra para seleccionar un área."),
    ("en", "es", "Although the committee had initially rejected the proposal, it was approved unanimously once the budget had been revised.",
     "Aunque el comité había rechazado inicialmente la propuesta, se aprobó por unanimidad una vez revisado el presupuesto."),
    ("en", "es", "She said she would call, but I haven't heard from her since.", "Dijo que llamaría, pero no he sabido nada de ella desde entonces."),
    ("en", "es", "Boss fight ahead: stock up on potions!", "Combate contra el jefe más adelante: ¡abastécete de pociones!"),
    ("es", "en", "Me quedé dormido y perdí el autobús.", "I overslept and missed the bus."),
    ("es", "en", "No me tomes el pelo, que hoy no estoy de humor.", "Don't pull my leg, I'm not in the mood today."),
    ("es", "en", "¿Me echas una mano con la mudanza?", "Can you give me a hand with the move?"),
    ("es", "en", "El pedido llegó incompleto y quiero que me devuelvan el dinero.", "The order arrived incomplete and I want my money back."),
    ("es", "en", "Se me olvidó guardar los cambios antes de cerrar el programa.", "I forgot to save the changes before closing the program."),
    ("es", "en", "El contrato entrará en vigor a partir de la fecha de su firma.", "The contract will take effect from the date of its signing."),
    ("fr", "es", "Vous n'avez pas les droits nécessaires pour ouvrir ce dossier.", "No tienes los permisos necesarios para abrir esta carpeta."),
    ("fr", "es", "Il pleut des cordes, on ferait mieux de rester à la maison.", "Llueve a cántaros, será mejor que nos quedemos en casa."),
    ("de", "es", "Bitte starten Sie den Computer neu, um das Update abzuschließen.", "Reinicia el equipo para completar la actualización."),
    ("de", "es", "Ich drücke dir die Daumen für die Prüfung.", "Te deseo suerte en el examen."),
    ("pt", "es", "Esqueceu a senha? Clique aqui para redefini-la.", "¿Olvidaste la contraseña? Haz clic aquí para restablecerla."),
    ("it", "es", "La spedizione è gratuita per gli ordini superiori a 30 euro.", "El envío es gratuito para pedidos superiores a 30 euros."),
    ("ru", "es", "Не удалось подключиться к серверу. Повторите попытку позже.", "No se pudo conectar al servidor. Vuelve a intentarlo más tarde."),
    ("ja", "es", "変更を保存しますか?", "¿Quieres guardar los cambios?"),
    ("zh", "es", "您的账户余额不足,请先充值。", "El saldo de tu cuenta es insuficiente; recárgala primero."),
]
# Escritas antes de probar los términos; varias son trampas para ellos.
RESERVE = [
    ("en", "es", "Push your changes before the next build.", "Sube tus cambios antes de la próxima compilación."),
    ("en", "es", "This release fixes a crash on startup.", "Esta versión corrige un cierre inesperado al iniciar."),
    ("en", "es", "Upgrade your plan to add more seats.", "Mejora tu plan para añadir más usuarios."),
    ("en", "es", "You're muted. Click the mic to speak.", "Estás silenciado. Haz clic en el micrófono para hablar."),
    ("en", "es", "He pushed the door and went in.", "Empujó la puerta y entró."),
    ("en", "es", "They want to build a new hospital.", "Quieren construir un nuevo hospital."),
    ("en", "es", "The company will release its results on Monday.", "La empresa publicará sus resultados el lunes."),
    ("en", "es", "The main door was closed.", "La puerta principal estaba cerrada."),
    ("en", "es", "Merge conflict: resolve it and commit again.", "Conflicto de fusión: resuélvelo y vuelve a hacer commit."),
    ("en", "es", "Swipe left to archive the chat.", "Desliza a la izquierda para archivar el chat."),
]
OTHERS = ("fr", "de", "pt", "it", "ru", "ja", "zh")
# Lo que aparece en el texto se le da al modelo como traducción de referencia.
TERMS = {"build is": "compilación", "next build": "próxima compilación",
         "pushed to": "subió cambios a", "push your changes": "sube tus cambios",
         "release": "versión", "roll back": "revertir", "commit": "commit", "crash": "cierre inesperado",
         "upgrade": "mejorar el plan"}
CONTEXT = "The text comes from a computer screen (apps, websites, chats). Use an informal, natural Spanish."
LANGUAGES = {"es": "Spanish", "en": "English"}
# La petición que recomienda la ficha de Hy-MT3.
PROMPT = ("Translate the following text into {language}. Note that you should only output "
          "the translated result without any additional explanation:\n\n{text}")
WITH_CONTEXT = ("[Background Information]\n" + CONTEXT + "\n\nPlease translate the following text into "
                "{language}, taking the provided background information into consideration.\n\n"
                "[Source Text]\n{text}")


def prompt(text, target, mode):
    language = LANGUAGES[target]
    if mode == "contexto":
        return WITH_CONTEXT.format(language=language, text=text)
    request = PROMPT.format(language=language, text=text)
    known = [f"{a} translates to {b}" for a, b in TERMS.items()
             if a in text.lower()] if mode == "términos" and target == "es" else []
    return "Reference the following translations:\n" + "\n".join(known) + "\n\n" + request if known else request


class Llama:
    """llama-server en este equipo, solo mientras dura la prueba."""

    mode = ""

    def __init__(self, server, model, *extra):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.process = subprocess.Popen(
            [server, "-m", model, "--host", "127.0.0.1", "--port", str(self.port), "--jinja",
             "-c", "4096", "-np", "1", "-t", str(min(4, os.cpu_count() or 4)), *extra],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        start = time.perf_counter()
        while True:
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health", timeout=2).close()
                break
            except OSError:
                if self.process.poll() is not None or time.perf_counter() - start > 120:
                    raise SystemExit("llama-server no arrancó") from None
                time.sleep(0.3)
        print(f"   listo en {time.perf_counter() - start:.1f} s")

    def translate(self, text, _source, target):
        body = {"messages": [{"role": "user", "content": prompt(text, target, self.mode)}],
                "temperature": 0, "max_tokens": 1500}
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/v1/chat/completions", json.dumps(body).encode(),
            {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=120) as response:
            return json.load(response)["choices"][0]["message"]["content"].strip()

    def memory(self):
        if sys.platform == "win32":
            peak = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"(Get-Process -Id {self.process.pid}).PeakWorkingSet64"],
                capture_output=True, text=True).stdout.strip()
            return int(peak) >> 20 if peak.isdigit() else "?"
        status = Path(f"/proc/{self.process.pid}/status")
        if not status.is_file():
            return "?"
        line = next(x for x in status.read_text().splitlines() if x.startswith("VmHWM"))
        return int(line.split()[1]) >> 10


def engine(kind, arguments):
    if kind == "llama":
        return Llama(*arguments)
    from core import offline_translation, translator
    if kind == "actual":
        for code in ("es", *OTHERS):
            if not offline_translation.downloaded(code):
                offline_translation.download(code)

    class Ours:
        @staticmethod
        def translate(text, source, target):
            if kind == "online":
                return translator._online(text, target)
            return offline_translation.translate(text, target) if source in ("en", "es", *OTHERS) else ""
    return Ours()


def score(chosen, cases, title, show=True):
    results = []
    for source, target, text, reference in cases:
        start = time.perf_counter()
        output = chosen.translate(text, source, target)
        results.append((source, target, text, reference, output, time.perf_counter() - start))
    print(f"== {title}")
    groups = {}
    for r in results:
        groups.setdefault(f"{r[0]}→{r[1]}" if {r[0], r[1]} == {"en", "es"} else "otros→es", []).append(r)
    for name, rows in groups.items():
        print(f"   {name:<9} chrF {chrf([r[4] for r in rows], [r[3] for r in rows]):5.1f}"
              f"   {sum(r[5] for r in rows) / len(rows):.2f} s por frase")
    for r in results if show else ():
        print(f"   {r[2]}\n      -> {r[4]}   ({r[5]:.1f} s)")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    kind, *arguments = sys.argv[1:] or ["actual"]
    chosen = engine(kind, arguments)
    try:
        score(chosen, CASES, kind, show=kind != "llama")
        score(chosen, RESERVE, f"{kind}, reserva")
        if kind != "llama":
            return
        english = [c for c in CASES if c[0] == "en"]
        for chosen.mode in ("términos", "contexto"):
            score(chosen, english, chosen.mode)
            score(chosen, RESERVE, f"{chosen.mode}, reserva")
        # Una pantalla entera de una vez, con un renglón por párrafo.
        for chosen.mode in ("", "contexto"):
            cases = english + RESERVE
            start = time.perf_counter()
            lines = chosen.translate("\n".join(c[2] for c in cases), "en", "es").split("\n")
            lines = [line for line in lines if line.strip()]
            print(f"== pantalla entera {chosen.mode}: {len(lines)} de {len(cases)} renglones, "
                  f"chrF {chrf(lines, [c[3] for c in cases]):.1f}, {time.perf_counter() - start:.1f} s")
            print("\n".join("   " + line for line in lines))
        print(f"   memoria máxima: {chosen.memory()} MB")
    finally:
        if kind == "llama":
            chosen.process.kill()


if __name__ == "__main__":
    main()
