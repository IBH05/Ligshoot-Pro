"""Compila el corrector y lo deja en corrector/dist con su propio Java.

Necesita un JDK 21 (con jlink) y Maven. El resultado es la carpeta que va junto
al programa como «corrector».
"""
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIST = HERE / "dist" / "corrector"
# Lo que LanguageTool usa de Java.
MODULES = "java.base,java.desktop,java.logging,java.management,java.naming,java.sql,java.xml,jdk.unsupported,jdk.charsets,jdk.localedata,jdk.zipfs"


def run(name, *args):
    program = shutil.which(name)
    if program is None:
        raise SystemExit(f"Falta {name} en el equipo")
    subprocess.run([program, *args], cwd=HERE, check=True)


def main():
    shutil.rmtree(HERE / "dist", ignore_errors=True)
    lib = DIST / "lib"
    run("mvn", "-q", "-B", "package", "dependency:copy-dependencies",
        f"-DoutputDirectory={lib}", "-DincludeScope=runtime")
    shutil.copy(HERE / "target" / "corrector.jar", lib)
    run("jlink", "--add-modules", MODULES, "--include-locales=es,en",
        "--strip-debug", "--no-header-files", "--no-man-pages",
        "--compress=zip-6", "--output", str(DIST / "runtime"))
    size = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
    print(f"Corrector listo en {DIST} ({size / 1024 / 1024:.0f} MB)")


if __name__ == "__main__":
    main()
