"""Velocidad, memoria y calidad de la traducción avanzada en este equipo (Windows).

    python tools/avanzada_bench.py                  # los ajustes de la app, en la misma máquina
    python tools/avanzada_bench.py REPO REV ARCHIVO SHA BYTES   # y otra, para comparar
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QUICKSNAP_DATA_DIR", str(Path(tempfile.gettempdir()) / "avanzada"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import advanced_translation as advanced  # noqa: E402
from translation_bench import chrf  # noqa: E402
from translation_dificil import CASES, RESERVE  # noqa: E402


def peak_mb(pid):
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          f"(Get-Process -Id {pid}).PeakPagedMemorySize64,"
                          f"(Get-Process -Id {pid}).PeakWorkingSet64"],
                         capture_output=True, text=True).stdout.split()
    return " / ".join(str(int(n) >> 20) for n in out)


def shares(server):
    """Cuánto se va en leer la petición y cuánto en escribir la traducción."""
    read, written, kept = [0, 0.0], [0, 0.0], 0
    original = json.load
    for case in [c for c in CASES if c[:2] == ("en", "es")][:8]:
        answers = []
        json.load = lambda response: answers.append(original(response)) or answers[-1]
        try:
            server.ask(advanced.prompt(case[2], "es"), 200, 60)
        finally:
            json.load = original
        times = answers[0].get("timings", {})
        kept += times.get("cache_n", 0)
        read[0] += times.get("prompt_n", 0)
        read[1] += times.get("prompt_ms", 0) / 1000
        written[0] += times.get("predicted_n", 0)
        written[1] += times.get("predicted_ms", 0) / 1000
    print(f"   8 frases de una en una: lee {read[0]} fichas en {read[1]:.1f} s ({kept} ya sabidas) "
          f"y escribe {written[0]} en {written[1]:.1f} s", flush=True)


def measure(title, model, slots, extra=(), show=False, detail=False, **setup):
    advanced.SLOTS = slots
    start = time.perf_counter()
    try:
        server = advanced.Server(advanced._program(), model, slots=slots, extra=extra, **setup).wait()
    except RuntimeError as exc:
        print(f"{title:<44} {exc}")
        return
    loaded = time.perf_counter() - start
    try:
        groups = {}
        for case in CASES + RESERVE:
            name = f"{case[0]}→{case[1]}" if {case[0], case[1]} == {"en", "es"} else "otros→es"
            groups.setdefault(name, []).append(case)
        report, rows, total = [], [], 0
        for name, cases in groups.items():
            start = time.perf_counter()
            found = advanced._ask_all(server, [c[2] for c in cases], cases[0][1],
                                      time.monotonic() + 200)
            total += time.perf_counter() - start
            lost = sum(text is None for text in found)
            found = [text or "" for text in found]
            report.append(f"{name} {chrf(found, [c[3] for c in cases]):.1f}" + (f" ({lost} sin traducir)" if lost else ""))
            rows += [f"      {c[2]}\n         -> {text}" for c, text in zip(cases, found)]
        print(f"{title:<44} {total:5.1f} s   {' · '.join(report)}   carga {loaded:.1f} s   "
              f"{peak_mb(server.process.pid)} MB", flush=True)
        if show:
            print("\n".join(rows), flush=True)
        if detail:
            shares(server)
    finally:
        server.stop()


# Las versiones de mradermacher traen mal la marca de fin («$»): nunca terminan.
FIXED = ["--override-kv", "tokenizer.ggml.eos_token_id=int:120020"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    print(platform_name(), os.cpu_count(), "hilos", advanced.memory_mb(), "MB")
    advanced.download()
    app = advanced._model_file(advanced.installed_size())
    print("tarjetas:", advanced.graphics(advanced._program()))
    start = time.perf_counter()
    print("ajuste:", advanced.tune(), f"en {time.perf_counter() - start:.1f} s", advanced.tuned())
    half = max(2, (os.cpu_count() or 4) // 2)
    if len(sys.argv) > 1:
        repo, revision, name, sha, size = sys.argv[1:6]
        other = advanced.folder() / name
        if not other.is_file():
            advanced._fetch(advanced._HF.format(repo, revision, name), sha, int(size), other, lambda _: None)
        measure("app, 4 a la vez", app, 4, threads=half)
        measure(f"{name}, 4 a la vez", other, 4, FIXED, threads=half, show=True)
        return
    every = os.cpu_count()
    # Dos vueltas: así se ve cuánto cambia la máquina sola.
    for turn in range(2):
        measure("app, 4 a la vez", app, 4, threads=half, detail=not turn)
        measure("todos los hilos", app, 4, threads=every, detail=not turn)
        measure("todos los hilos solo al leer", app, 4, ["-tb", str(every)], threads=half)
        measure("sin reordenar", app, 4, ["--no-repack"], threads=half)
        measure("6 a la vez, todos los hilos", app, 6, threads=every)
        measure("8 a la vez, todos los hilos", app, 8, threads=every)
        measure("sin espera activa", app, 4, ["--poll", "0"], threads=half)


def platform_name():
    return subprocess.run(["powershell", "-NoProfile", "-Command",
                           "(Get-CimInstance Win32_Processor).Name"],
                          capture_output=True, text=True).stdout.strip()


if __name__ == "__main__":
    main()
