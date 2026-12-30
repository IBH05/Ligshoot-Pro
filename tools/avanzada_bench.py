"""Velocidad, memoria y calidad de la traducción avanzada en este equipo (Windows).

    python tools/avanzada_bench.py                  # la versión que usa la app
    python tools/avanzada_bench.py REPO REV ARCHIVO SHA BYTES   # y otra, para comparar
"""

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


def measure(title, model, slots, extra=(), show=False, **setup):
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
    finally:
        server.stop()


TEMPLATE = Path(tempfile.gettempdir()) / "hy.jinja"
TEMPLATE.write_text("<｜hy_begin▁of▁sentence｜>{% for m in messages %}{% if m['role'] == 'user' %}<｜hy_User｜>"
                    "{{ m['content'] }}{% endif %}{% endfor %}<｜hy_Assistant｜>", encoding="utf-8")
FIXED = ["--chat-template-file", str(TEMPLATE)]


def diagnose(model, threads):
    """Qué contesta en bruto, con su plantilla y con la oficial."""
    import json
    import urllib.request
    for title, extra in (("suya", []), ("oficial", FIXED)):
        server = advanced.Server(advanced._program(), model, extra=extra, threads=threads).wait()
        try:
            for path, body in (("/props", None), ("/v1/chat/completions", {
                    "messages": [{"role": "user", "content": advanced.prompt("Save the file.", "es")}],
                    "temperature": 0, "max_tokens": 40, "return_tokens": True, "__verbose": True})):
                request = urllib.request.Request(
                    f"http://127.0.0.1:{server.port}{path}", body and json.dumps(body).encode(),
                    {"Content-Type": "application/json", "Authorization": f"Bearer {server._key}"})
                reply = json.load(server._open(request, timeout=60))
                keep = ({k: str(reply.get(k))[:700] for k in ("chat_template", "bos_token", "eos_token")}
                        if body is None else reply["choices"][0])
                print(title, path, json.dumps(keep, ensure_ascii=False), flush=True)
        finally:
            server.stop()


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
        diagnose(other, half)
        measure("app, 4 a la vez", app, 4, threads=half)
        measure(f"{name}, 4 a la vez", other, 4, FIXED, threads=half, show=True)
        return
    measure("app, de una en una", app, 1, threads=half)
    measure("app, 4 a la vez", app, 4, threads=half, show=True)
    measure("app, 8 a la vez", app, 8, threads=half)
    measure("app, 4 a la vez, todos los hilos", app, 4, threads=os.cpu_count())
    measure("app, 4 a la vez, sin reordenar", app, 4, ["--no-repack"], threads=half)
    measure("app, 4 a la vez, memoria q8", app, 4, ["-ctk", "q8_0", "-ctv", "q8_0"], threads=half)


def platform_name():
    return subprocess.run(["powershell", "-NoProfile", "-Command",
                           "(Get-CimInstance Win32_Processor).Name"],
                          capture_output=True, text=True).stdout.strip()


if __name__ == "__main__":
    main()
