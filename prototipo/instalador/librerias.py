"""Busca programas que pidan librerías de Visual C++ que no traen consigo.

En el equipo de quien programa siempre están; en un Windows recién instalado, no.
"""
import re
import sys
from pathlib import Path

import pefile

RUNTIME = re.compile(r"^(vcruntime|msvcp|concrt|vcomp)\d+.*\.dll$", re.IGNORECASE)


def needs(path):
    try:
        pe = pefile.PE(str(path), fast_load=True)
    except pefile.PEFormatError:
        return set()
    pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
    names = {entry.dll.decode().lower() for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])}
    return {name for name in names if RUNTIME.match(name)}


missing = 0
for root in map(Path, sys.argv[1:]):
    files = [root] if root.is_file() else [f for f in root.rglob("*") if f.suffix.lower() in (".exe", ".dll", ".pyd")]
    carried = {f.name.lower() for f in files}
    wanted = {}
    for file in files:
        for name in needs(file) - carried:
            wanted.setdefault(name, file.name)
    missing += len(wanted)
    print(f"{'FALLA' if wanted else 'ok   '} {root.name}: {len(files)} archivos", *(f"· {n} (lo pide {f})" for n, f in wanted.items()))
sys.exit(bool(missing))
