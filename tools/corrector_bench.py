"""Mide el corrector como lo usa F8: aplicando la primera sugerencia de cada falta.

    python corrector/empaquetar.py && python tools/corrector_bench.py [-v]
"""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "corrector" / "dist" / "corrector"
JAVA = DIST / "runtime" / "bin" / ("java.exe" if os.name == "nt" else "java")


def apply_first(text, matches):
    units = text.encode("utf-16-le")
    limit = len(units) // 2
    for m in sorted(matches, key=lambda m: -m["from"]):
        if m["replacements"] and m.get("sure", True) and m["to"] <= limit:
            new = m["replacements"][0].encode("utf-16-le")
            units = units[:m["from"] * 2] + new + units[m["to"] * 2:]
            limit = m["from"]
    return units.decode("utf-16-le")


def main():
    cases = [line.split("\t") for line in
             (ROOT / "tools" / next((a for a in sys.argv[1:] if a.endswith(".tsv")), "corrector_casos.tsv")).read_text("utf-8").splitlines()
             if line and not line.startswith("#")]
    requests = "".join(json.dumps({"text": text, "lang": lang}) + "\n" for lang, text, _ in cases)
    done = subprocess.run([str(JAVA), "-Xmx300m", "-XX:+UseSerialGC", "-cp", "lib/*", "Corrector"],
                          cwd=DIST, input=requests.encode(), capture_output=True, check=True)
    answers = [json.loads(line) for line in done.stdout.decode().splitlines()]
    score = {}
    for (lang, text, wanted), answer in zip(cases, answers):
        kind = f"{lang} {'correctas intactas' if text == wanted else 'con faltas arregladas'}"
        got = apply_first(text, answer["matches"])
        ok, total = score.get(kind, (0, 0))
        score[kind] = (ok + (got == wanted), total + 1)
        if got != wanted and "-v" in sys.argv:
            print(f"  [{lang}] {text}\n      sale    {got}\n      debería {wanted}")
    for kind, (ok, total) in sorted(score.items()):
        print(f"{kind:<34} {ok:>2} de {total}")


if __name__ == "__main__":
    main()
