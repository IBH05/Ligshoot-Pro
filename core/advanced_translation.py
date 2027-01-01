"""Traducción avanzada en este equipo: Hy-MT3 1.8B (Tencent, Apache-2.0) con llama.cpp.

Va aparte de `offline_translation`: entiende frases hechas y un centenar de
idiomas, pero pide más memoria. El programa (`llama-server`) y el modelo se
descargan una vez, con versión y huella fijas, y solo escuchan en este equipo.

Cada equipo es distinto: la primera vez se mide si va más rápido la tarjeta
gráfica o el procesador, y se recuerda.
"""

import ctypes
import hashlib
import http.client
import json
import logging
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from collections import OrderedDict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from core import stopping
from core.settings import data_dir

log = logging.getLogger(__name__)
# (dirección, huella, bytes). El paquete con Vulkan trae también lo necesario
# para usar solo el procesador, con una versión para cada familia.
RUNTIME = ("https://github.com/ggml-org/llama.cpp/releases/download/b13810/"
           "llama-b13810-bin-win-vulkan-x64.zip",
           "7850b6925a12084c97f459ef95c710d979319f3fa1975d5f10f797418b9eb87a", 31227762)
RUNTIME_TAG = "b13810"
_WANTED = re.compile(r"^(llama-server(-impl)?|llama|llama-common|mtmd|ggml.*|libomp.*|LICENSE.*)"
                     r"(\.exe|\.dll|)$", re.IGNORECASE)
_HF = "https://huggingface.co/{}/resolve/{}/{}"
# tamaño -> (dirección, huella, bytes, MB de memoria al traducir, opciones)
MODELS = {
    "normal": (_HF.format("tencent/Hy-MT3-1.8B-GGUF", "02969629feae5b30a9c084179517a5de188f8862",
                          "Hy-MT3-1.8B-Q4_K_M.gguf"),
               "bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942", 1348432160, 1600, ()),
    # Algo menos precisa; con menos bits (IQ2) ya inventa palabras.
    "ligero": (_HF.format("mradermacher/Hy-MT3-1.8B-i1-GGUF",
                          "cd6e3cb93f4c2d90bcc474d1f2fd95ec2d52c2af", "Hy-MT3-1.8B.i1-Q3_K_M.gguf"),
               "41d295931796d3f82a24268646f87911b9dc360ebc1dc06fa310f0453e3a5a66", 951023424, 1250,
               # Trae mal la marca de fin («$») y sin esto no termina nunca.
               ("--override-kv", "tokenizer.ggml.eos_token_id=int:120020")),
}
SLOTS = 4               # párrafos a la vez
CONTEXT = 2560          # fichas, a repartir entre todos
MAX_CHARS = 600         # más largo se parte por frases
RETRY_AFTER = (2, 5, 15)        # segundos entre intentos de descarga
BUDGET = 75             # segundos para una captura, carga incluida; el motor corta a los 120
CACHE_SIZE = 500
LANGUAGES = {"es": "Spanish", "en": "English", "fr": "French", "de": "German",
             "it": "Italian", "pt": "Portuguese", "ca": "Catalan", "ja": "Japanese",
             "zh": "Chinese", "ko": "Korean", "ru": "Russian"}
# La petición que recomienda la ficha del modelo.
PROMPT = ("Translate the following text into {language}. Note that you should only output "
          "the translated result without any additional explanation:\n\n{text}")
# Botones y menús sueltos: sin contexto se traducen mal, y así son instantáneos.
LABELS = {"es": {
    "home": "Inicio", "file": "Archivo", "edit": "Editar", "view": "Ver", "save": "Guardar",
    "save as": "Guardar como", "open": "Abrir", "close": "Cerrar", "share": "Compartir",
    "settings": "Configuración", "preferences": "Preferencias", "learn more": "Más información",
    "out of stock": "Agotado", "sign in": "Iniciar sesión", "log in": "Iniciar sesión",
    "sign up": "Registrarse", "sign out": "Cerrar sesión", "log out": "Cerrar sesión",
    "search": "Buscar", "cancel": "Cancelar", "delete": "Eliminar", "back": "Atrás",
    "next": "Siguiente", "previous": "Anterior", "done": "Listo", "submit": "Enviar",
    "send": "Enviar", "reply": "Responder", "download": "Descargar", "upload": "Subir",
    "copy": "Copiar", "paste": "Pegar", "cut": "Cortar", "undo": "Deshacer", "redo": "Rehacer",
    "help": "Ayuda", "tools": "Herramientas", "window": "Ventana", "print": "Imprimir",
    "add to cart": "Añadir al carrito", "checkout": "Finalizar compra", "cart": "Carrito",
    "pricing": "Precios", "dashboard": "Panel", "billing": "Facturación", "follow": "Seguir",
    "like": "Me gusta", "comments": "Comentarios", "notifications": "Notificaciones",
    "subscribe": "Suscribirse", "loading...": "Cargando...", "ok": "Aceptar",
}}
# (cuándo, término, traducción de referencia para el modelo)
TERMS = {"es": [(re.compile(pattern, re.IGNORECASE), term, meaning) for pattern, term, meaning in (
    (r"\b(?:the|this|next|last|latest|failed|broken|new|nightly) build\b", "build", "compilación"),
    (r"\bpush(?:ed|ing)?\b.*\b(?:changes|commits?|code|main|master|origin|branch)\b",
     "push", "subir cambios"),
    (r"\bpull requests?\b", "pull request", "pull request"),
    (r"\bcommit(?:ted)? (?:again|your|the|this|changes|message|history)\b", "commit", "hacer commit"),
    (r"\b(?:this|last|latest|next|new|previous) release\b", "release", "versión"),
    (r"\broll(?:ed|ing)? back\b", "roll back", "revertir"),
    (r"\bcrash(?:es|ed|ing)? (?:on|at|when|during) \w+", "crash", "cierre inesperado"),
    (r"\bout of stock\b", "out of stock", "agotado"),
    (r"\bsign(?:ed)? in\b|\blog(?:ged)? in\b", "sign in", "iniciar sesión"),
    (r"\bthread\b.*\b(?:reply|replies|post|comments?)\b", "thread", "hilo"),
)]}
_STOPWORDS = {
    "es": "el los las una del y en con por para está más pero como este esta es lo al se su que no sin sobre",
    "en": "the and of to in is for on with that this you your are it not be from was have has can will",
    "fr": "le les des une du et est dans pour pas vous nous sur avec ce cette au aux qui ne je il elle",
    "pt": "o os as um uma do da dos das e em não para com por mais você seu sua está ao foi são",
    "it": "il lo gli di del della e è in per non con che una sono nel alla questo questa più si ha",
    "de": "der die das und ist nicht ein eine den dem mit für auf sie wir ich zu von im sich",
    "ca": "el els les una del i en amb per més però com aquest aquesta és al no què són",
}
_STOPWORDS = {language: frozenset(words.split()) for language, words in _STOPWORDS.items()}
_SENTENCE = re.compile(r"(?<=[.!?…。！？])\s*(?=\S)")
_cache = OrderedDict()      # (idioma, texto) -> traducción
_lock = threading.Lock()
_server = None


# -- Instalación -------------------------------------------------------

def folder():
    return data_dir() / "models" / "hy_mt3"


def memory_mb():
    """(MB de memoria del equipo, MB libres)."""
    if sys.platform != "win32":
        page = os.sysconf("SC_PAGE_SIZE")
        return (os.sysconf("SC_PHYS_PAGES") * page >> 20,
                os.sysconf("SC_AVPHYS_PAGES") * page >> 20)

    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (name, ctypes.c_ulonglong) for name in (
                "total", "free", "total_page", "free_page", "total_virtual",
                "free_virtual", "extended")]
    status = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status.total >> 20, status.free >> 20


def supported():
    return sys.platform == "win32" and platform.machine().upper() in ("AMD64", "X86_64")


def size_for(total_mb):
    """Qué tamaño del modelo conviene a un equipo con esa memoria."""
    return "ligero" if total_mb < 7500 else "normal"


def _program():
    return folder() / RUNTIME_TAG / "llama-server.exe"


def _model_file(size):
    return folder() / MODELS[size][0].rsplit("/", 1)[1]


def installed_size():
    """El tamaño descargado, o "" si falta algo."""
    if not _program().is_file():
        return ""
    return next((size for size in MODELS if _model_file(size).is_file()), "")


def installed():
    return supported() and bool(installed_size())


def _fetch(url, expected, size, destination, advance):
    """Descarga; un corte pasajero se reintenta solo, desde donde se quedó."""
    told = 0

    def reached(have):
        nonlocal told
        if have > told:         # al reintentar no se cuenta dos veces
            advance(have - told)
            told = have

    for wait in (*RETRY_AFTER, None):
        try:
            return _fetch_once(url, expected, size, destination, reached)
        except (OSError, http.client.HTTPException) as exc:
            # 4xx: el archivo no está o no se permite; insistir no sirve.
            if wait is None or 400 <= getattr(exc, "code", 0) < 500:
                raise OSError(str(exc)) from exc
            log.info("Descarga cortada (%s): se reintenta", exc)
            time.sleep(wait)


def _fetch_once(url, expected, size, destination, reached):
    part = destination.with_name(destination.name + ".part")
    digest = hashlib.sha256()
    have = 0
    if part.is_file() and part.stat().st_size < size:
        with part.open("rb") as existing:
            while block := existing.read(1 << 20):
                digest.update(block)
                have += len(block)
    request = urllib.request.Request(url, headers={"User-Agent": "QuickSnap"})
    if have:
        request.add_header("Range", f"bytes={have}-")
    with urllib.request.urlopen(request, timeout=60) as response:
        if have and response.status != 206:     # no admite seguir: desde cero
            digest, have = hashlib.sha256(), 0
        reached(have)
        with part.open("ab" if have else "wb") as out:
            while block := response.read(1 << 20):
                out.write(block)
                digest.update(block)
                have += len(block)
                reached(have)
    if have < size:             # la conexión se cerró sin avisar: queda para seguir
        raise OSError("la descarga llegó incompleta")
    if digest.hexdigest() != expected:
        part.unlink()
        raise RuntimeError("El archivo descargado no es el esperado. Vuelve a intentarlo.")
    part.replace(destination)


def download(progress=None):
    """Instala programa y modelo. Llamar fuera del hilo de la interfaz."""
    size = size_for(memory_mb()[0])
    model_url, model_hash, model_bytes, *_ = MODELS[size]
    total, done = RUNTIME[2] + model_bytes, 0
    folder().mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(folder()).free < total * 1.2:
        raise RuntimeError(f"Hacen falta {total * 1.2 / 1e9:.1f} GB libres en el disco.")

    def advance(count):
        nonlocal done
        done += count
        if progress:
            progress(min(99, done * 100 // total))

    try:
        if not _program().is_file():
            package = folder() / "programa.zip"
            _fetch(*RUNTIME, package, advance)
            _unpack(package, _program().parent)
            package.unlink()
        if not _model_file(size).is_file():
            _fetch(model_url, model_hash, model_bytes, _model_file(size), advance)
    except OSError as exc:
        log.warning("Descarga de la traducción avanzada: %s", exc)
        raise RuntimeError("Se cortó la descarga. Al reintentar sigue donde se quedó.") from exc


def _unpack(package, destination):
    """Solo lo que usa el servidor; se renombra al final para no dejarlo a medias."""
    temp = destination.with_name(destination.name + ".tmp")
    shutil.rmtree(temp, ignore_errors=True)
    temp.mkdir(parents=True)
    with zipfile.ZipFile(package) as archive:
        for entry in archive.infolist():
            name = Path(entry.filename).name
            if not entry.is_dir() and _WANTED.match(name):
                with archive.open(entry) as source, (temp / name).open("wb") as out:
                    shutil.copyfileobj(source, out)
    shutil.rmtree(destination, ignore_errors=True)
    temp.replace(destination)


# -- El servidor -------------------------------------------------------

def _tie_to_this_process(process):
    """Si este proceso muere, aunque sea de golpe, Windows cierra también al hijo."""
    if sys.platform != "win32":
        return None

    class Limits(ctypes.Structure):
        _fields_ = [("times", ctypes.c_longlong * 2), ("flags", ctypes.c_uint32),
                    ("sizes", ctypes.c_size_t * 2), ("active", ctypes.c_uint32),
                    ("affinity", ctypes.c_size_t), ("classes", ctypes.c_uint32 * 2),
                    ("io", ctypes.c_ulonglong * 6), ("memory", ctypes.c_size_t * 4)]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = ctypes.c_void_p
    job = kernel.CreateJobObjectW(None, None)
    limits = Limits(flags=0x2000)                       # KILL_ON_JOB_CLOSE
    done = (kernel.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(limits),
                                           ctypes.sizeof(limits))
            and kernel.AssignProcessToJobObject(ctypes.c_void_p(job),
                                                ctypes.c_void_p(int(process._handle))))
    if not done:
        log.warning("Sin vínculo con llama-server: error %s", ctypes.get_last_error())
    return job      # sin cerrarlo: dura lo que este proceso


class Server:
    """Un `llama-server` que solo escucha en este equipo y pide una clave al azar."""

    def __init__(self, program, model, gpu="", threads=0, slots=SLOTS, extra=()):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self._key = secrets.token_hex(16)
        command = [str(program), "-m", str(model), "--host", "127.0.0.1",
                   "--port", str(self.port), "--jinja", "-np", str(slots), "-kvu",
                   "-c", str(CONTEXT), "-ub", "256", "--load-mode", "none",
                   "--cache-ram", "0", "--no-cache-idle-slots", "--ctx-checkpoints", "0",
                   "--no-ui", "--no-slots", "--fit", "off", "--log-disable", *extra]
        command += ["--device", gpu, "-ngl", "99"] if gpu else ["--device", "none"]
        if threads:
            command += ["-t", str(threads)]
        environment = {**os.environ, "LLAMA_API_KEY": self._key}
        # Las librerías de Visual C++ vienen con el motor empaquetado.
        environment["PATH"] = os.pathsep.join(
            [getattr(sys, "_MEIPASS", ""), environment.get("PATH", "")]).strip(os.pathsep)
        # Sin consola y con menos prioridad: que el resto del equipo no se atasque.
        flags = 0x0800_4000 if sys.platform == "win32" else 0
        self.process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, env=environment, creationflags=flags)
        self._job = _tie_to_this_process(self.process)
        self._asking = set()

    # Sin proxy: es este mismo equipo.
    _open = staticmethod(urllib.request.build_opener(urllib.request.ProxyHandler({})).open)

    def wait(self, seconds=40):
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            if self.process.poll() is not None:
                raise RuntimeError(f"el traductor se cerró al arrancar ({self.process.returncode})")
            try:
                self._open(f"http://127.0.0.1:{self.port}/health", timeout=2).close()
                return self
            except OSError:
                time.sleep(0.1)
        self.stop()
        raise RuntimeError("el traductor tardó demasiado en arrancar")

    def ask(self, content, limit, timeout):
        body = {"messages": [{"role": "user", "content": content}],
                "temperature": 0, "max_tokens": limit}
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=max(1, timeout))
        self._asking.add(connection)
        try:
            connection.request("POST", "/v1/chat/completions", json.dumps(body).encode(), {
                "Content-Type": "application/json", "Authorization": f"Bearer {self._key}"})
            response = connection.getresponse()
            if response.status != 200:
                raise OSError(f"respuesta {response.status}")
            choice = json.load(response)["choices"][0]
        finally:
            self._asking.discard(connection)
            connection.close()
        return choice["message"]["content"].strip() if choice["finish_reason"] == "stop" else ""

    def hang_up(self):
        """Corta lo que se esté pidiendo: al perder la conexión, deja de generar."""
        for connection in list(self._asking):
            try:
                connection.sock.shutdown(socket.SHUT_RDWR)
            except (OSError, AttributeError):   # ya había terminado
                pass

    def alive(self):
        return self.process.poll() is None

    def stop(self):
        if self.alive():
            self.process.kill()
        self.process.wait()


# -- Ajuste a cada equipo ----------------------------------------------

_SAMPLE = ["The file could not be saved because the disk is full.",
           "Your order has shipped and will arrive on Friday.",
           "Check your internet connection and try again.",
           "Only the owner of this document can change it."]
_EXPECTED = ("disco", "viernes", "conexión", "documento")


def graphics(program):
    """Las tarjetas que puede usar llama.cpp: ["Vulkan0", …]."""
    try:
        out = subprocess.run([str(program), "--list-devices"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=30,
                             stdin=subprocess.DEVNULL,
                             creationflags=0x0800_0000 if sys.platform == "win32" else 0).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return re.findall(r"^\s+(Vulkan\d+):", out, re.MULTILINE)


def _start(size, setup, seconds=40):
    return Server(_program(), _model_file(size), extra=MODELS[size][4], **setup).wait(seconds)


def _time_setup(size, setup):
    """Segundos que tarda en traducir la muestra, o None si falla o traduce mal."""
    server = None
    try:
        server = _start(size, setup, 60)
        start = time.monotonic()
        found = _ask_all(server, _SAMPLE, "es", start + 40)
        seconds = time.monotonic() - start
        good = sum(word in (text or "").lower() for word, text in zip(_EXPECTED, found))
        # Hay controladores gráficos que devuelven basura: no basta con que responda.
        return seconds if good >= 3 else None
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        log.info("Ajuste %s: %s", setup, exc)
        return None
    finally:
        if server:
            server.stop()


def _plain_setup():
    # La mitad de los hilos suele equivaler a los núcleos de verdad.
    return {"threads": max(2, (os.cpu_count() or 4) // 2)}


def tune():
    """Mide las opciones de este equipo y guarda la más rápida."""
    size = installed_size()
    logical = os.cpu_count() or 4
    options = [_plain_setup()]
    if logical <= 8:
        options.append({"threads": logical})
    options += [{"gpu": device} for device in graphics(_program())[:2]]
    results = [(seconds, setup) for setup in options
               if (seconds := _time_setup(size, setup)) is not None]
    if not results:
        raise RuntimeError("la traducción avanzada no funciona en este equipo")
    seconds, setup = min(results, key=lambda r: r[0])
    log.info("Traducción avanzada: %s", [(round(s, 1), o) for s, o in results])
    saved = {"runtime": RUNTIME_TAG, "model": _model_file(size).name, "setup": setup,
             "seconds": round(seconds, 2)}
    (folder() / "ajuste.json").write_text(json.dumps(saved), encoding="utf-8")
    return setup


def tuned():
    """Lo medido en este equipo, o None si falta o es de otra versión."""
    try:
        saved = json.loads((folder() / "ajuste.json").read_text(encoding="utf-8"))
        if (saved["runtime"], saved["model"]) == (RUNTIME_TAG, _model_file(installed_size()).name):
            return saved
    except (OSError, ValueError, KeyError):
        pass
    return None


def _running():
    """El servidor abierto; si no lo hay, se abre con el mejor ajuste."""
    global _server
    if _server and _server.alive():
        return _server
    size = installed_size()
    if memory_mb()[1] < MODELS[size][3] * 0.8:
        raise RuntimeError("no hay memoria libre suficiente")
    saved = tuned()
    setup = saved["setup"] if saved else _plain_setup()
    try:
        _server = _start(size, setup)
    except RuntimeError:
        # P. ej. cambió la tarjeta o su controlador: la próxima vez, solo el procesador.
        (folder() / "ajuste.json").unlink(missing_ok=True)
        raise
    return _server


def _stop():
    global _server
    if _server:
        _server.stop()
    _server = None


def close():
    with _lock:
        _stop()


def prepare():
    """Tras instalar: ajusta a este equipo."""
    with _lock:
        _stop()
        tune()


def warm():
    """Va abriendo el servidor mientras se lee la imagen. Los fallos salen al traducir."""
    try:
        with _lock:
            _running()
    except (RuntimeError, OSError) as exc:
        log.info("Precarga: %s", exc)


def remove():
    """Borra programa y modelo para recuperar el disco."""
    with _lock:
        _stop()
        shutil.rmtree(folder(), ignore_errors=True)


def status():
    size = installed_size() or size_for(memory_mb()[0])
    saved = tuned() if installed() else None
    return {"supported": supported(), "installed": installed(),
            "size": (RUNTIME[2] + MODELS[size][2]) // 1_000_000, "memory": MODELS[size][3],
            "light": size == "ligero",
            "device": "" if not saved else "gráfica" if saved["setup"].get("gpu") else "procesador",
            # Por párrafo corto, traduciendo varios a la vez.
            "seconds": round(saved["seconds"] / len(_SAMPLE), 1) if saved else None}


# -- Traducir ----------------------------------------------------------

def language_of(text):
    """El idioma si está claro ("es", "en", "fr"…); si no, ""."""
    if re.search("[ñ¿¡]", text.lower()):
        return "es"
    words = re.findall(r"[^\W\d_]+", text.lower())
    scores = sorted(((sum(w in known for w in words), language)
                     for language, known in _STOPWORDS.items()), reverse=True)
    (best, language), (second, _) = scores[:2]
    return language if best >= 2 and best > second else ""


def prompt(text, target):
    known = [f"{term} translates to {meaning}" for pattern, term, meaning in TERMS.get(target, ())
             if pattern.search(text)]
    request = PROMPT.format(language=LANGUAGES[target], text=text)
    if known:
        return "Reference the following translations:\n" + "\n".join(known) + "\n\n" + request
    return request


def _pieces(text):
    """Trozos de hasta MAX_CHARS, cortando entre frases."""
    if len(text) <= MAX_CHARS:
        return [text]
    pieces = [""]
    for sentence in _SENTENCE.split(text):
        while len(sentence) > MAX_CHARS:
            cut = sentence.rfind(" ", 0, MAX_CHARS)
            cut = cut if cut > 0 else MAX_CHARS
            pieces += [sentence[:cut], ""]
            sentence = sentence[cut:].strip()
        if pieces[-1] and len(pieces[-1]) + len(sentence) >= MAX_CHARS:
            pieces.append("")
        pieces[-1] = f"{pieces[-1]} {sentence}".strip()
    return [piece for piece in pieces if piece]


def _credible(source, result):
    """Un modelo pequeño puede divagar: una etiqueta no se convierte en un párrafo."""
    dense = sum(c >= "\u3000" for c in source)      # chino, japonés y coreano ocupan menos
    return bool(result) and len(result) <= 40 + 3 * (len(source) + 4 * dense)


def _ask_all(server, texts, target, deadline, advance=None):
    """Las traducciones, varias a la vez; None donde no se pudo.

    `advance(i, traducción)` se llama en este hilo según van llegando. Si se
    cancela, no espera a las que están a medias.
    """
    def one(text):
        parts = []
        for piece in _pieces(text):
            left = deadline - time.monotonic()
            if left <= 0:
                return None
            dense = sum(c >= "\u3000" for c in piece)
            try:
                result = server.ask(prompt(piece, target), 40 + len(piece) // 2 + 3 * dense, left)
            except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
                log.warning("Traducción avanzada: %s", type(exc).__name__)
                return None
            if not _credible(piece, result):
                return None
            parts.append(" ".join(result.split()))
        return " ".join(parts)

    pool = ThreadPoolExecutor(SLOTS)
    try:
        jobs = {pool.submit(one, text): i for i, text in enumerate(texts)}
        results = [None] * len(texts)
        waiting = set(jobs)
        while waiting:
            done, waiting = wait(waiting, 0.1, FIRST_COMPLETED)
            stopping.check()
            for job in done:
                i = jobs[job]
                results[i] = job.result()
                if advance:
                    advance(i, results[i])
        return results
    except stopping.Stopped:
        pool.shutdown(wait=False, cancel_futures=True)      # primero, que no empiecen más
        server.hang_up()
        raise
    finally:
        pool.shutdown(wait=False)


def _known(texts, target):
    """Lo que no necesita al modelo: ya traducido, etiquetas y lo recordado."""
    found = {}
    for text in dict.fromkeys(texts):
        if language_of(text) == target:
            found[text] = text
        elif label := LABELS.get(target, {}).get(text.strip().lower()):
            found[text] = label.upper() if text.isupper() and len(text) > 2 else label
        elif (target, text) in _cache:
            _cache.move_to_end((target, text))
            found[text] = _cache[target, text]
    return found


def estimate(texts, target):
    """Segundos que tardaría en este equipo, según lo que se midió al instalar."""
    known = _known(texts, target)
    # Un carácter chino o japonés da tanto trabajo como unas tres letras.
    letters = sum(len(text) + 2 * sum(c >= "\u3000" for c in text)
                  for text in dict.fromkeys(texts) if text not in known)
    saved = tuned()
    seconds = saved["seconds"] if saved else len(_SAMPLE)
    return seconds * letters / sum(map(len, _SAMPLE))


def translate(texts, target="es", budget=BUDGET, advance=None):
    """Una traducción por texto; None donde no se pudo. RuntimeError si no arranca.

    `advance(i, traducción, siguen)` avisa de cada una en cuanto está; `siguen`
    dice si detrás vienen otras que ya estaban listas.
    """
    if target not in LANGUAGES:
        raise RuntimeError("ese idioma no está disponible")

    def tell(ready):
        places = [i for i, text in enumerate(texts) if text in ready]
        for i in places if advance else ():
            advance(i, ready[texts[i]], i != places[-1])

    found = _known(texts, target)
    tell(found)
    pending = [text for text in dict.fromkeys(texts) if text not in found]

    def arrived(i, result):
        found[pending[i]] = result
        if result:              # se recuerda ya: aunque se cancele, no se repite
            _cache[target, pending[i]] = result
            if len(_cache) > CACHE_SIZE:
                _cache.popitem(last=False)
        tell({pending[i]: result})

    if pending:
        deadline = time.monotonic() + budget
        with _lock:
            stopping.check()
            _ask_all(_running(), pending, target, deadline, arrived)
    return [found[text] for text in texts]
