"""Banco de la traducción sin internet, con textos como los de una pantalla.

    python tools/translation_bench.py          # descarga los modelos si faltan

Puntúa con chrF (coincidencia de trozos de 1 a 6 letras con una referencia):
sirve para comparar ajustes entre sí, no como nota absoluta.
"""

import collections
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import offline_translation as offline  # noqa: E402

# (inglés, español)
PAIRS = [
    ("Save", "Guardar"),
    ("File", "Archivo"),
    ("Sign In", "Iniciar sesión"),
    ("Settings", "Configuración"),
    ("Share", "Compartir"),
    ("Home", "Inicio"),
    ("Sign up for free", "Regístrate gratis"),
    ("Add to cart", "Añadir al carrito"),
    ("View All Results", "Ver todos los resultados"),
    ("LEARN MORE", "MÁS INFORMACIÓN"),
    ("TERMS OF SERVICE", "CONDICIONES DEL SERVICIO"),
    ("Downloading 3 of 12 files (45.7 MB remaining)",
     "Descargando 3 de 12 archivos (quedan 45,7 MB)"),
    ("Unable to connect. Check your password and retry.",
     "No se puede conectar. Comprueba tu contraseña y vuelve a intentarlo."),
    ("Your session will expire in 5 minutes.", "Tu sesión expirará en 5 minutos."),
    ("Are you sure you want to delete this file?",
     "¿Seguro que quieres eliminar este archivo?"),
    ("The quarterly report is due on Friday morning.",
     "El informe trimestral hay que entregarlo el viernes por la mañana."),
    ("John Smith commented on your pull request.",
     "John Smith comentó tu pull request."),
    ("Out of stock", "Agotado"),
    ("Last updated 2 hours ago", "Actualizado hace 2 horas"),
    ("Restart now to apply the update", "Reinicia ahora para aplicar la actualización"),
    ("We use cookies to improve your experience on our website.",
     "Usamos cookies para mejorar tu experiencia en nuestro sitio web."),
    ("Press any key to continue", "Pulsa cualquier tecla para continuar"),
    ("This video is not available in your country.",
     "Este video no está disponible en tu país."),
    ("• Unlimited storage", "• Almacenamiento ilimitado"),
    ("Free shipping on orders over $50.", "Envío gratis en pedidos superiores a 50 $."),
]


def chrf(hypotheses, references):
    """chrF2 sobre todo el conjunto, de 0 a 100."""
    match, made, wanted = [0] * 6, [0] * 6, [0] * 6
    for hypothesis, reference in zip(hypotheses, references):
        for n in range(1, 7):
            def grams(text):
                return collections.Counter(text[i:i + n] for i in range(len(text) - n + 1))
            h, r = grams(hypothesis), grams(reference)
            match[n - 1] += sum((h & r).values())
            made[n - 1] += sum(h.values())
            wanted[n - 1] += sum(r.values())
    precision = sum(m / max(1, t) for m, t in zip(match, made)) / 6
    recall = sum(m / max(1, t) for m, t in zip(match, wanted)) / 6
    return 100 * 5 * precision * recall / max(1e-9, 4 * precision + recall)


def measure(name, translate):
    for target in ("es", "en"):
        sources = [p[0] if target == "es" else p[1] for p in PAIRS]
        references = [p[1] if target == "es" else p[0] for p in PAIRS]
        start = time.perf_counter()
        # De una en una: así llegan los bloques sueltos de una pantalla.
        outputs = [translate(text, target) for text in sources]
        seconds = time.perf_counter() - start
        print(f"== {name} → {target}: chrF {chrf(outputs, references):.1f} en {seconds:.1f} s")
        for source, output, reference in zip(sources, outputs, references):
            if output != reference:
                print(f"   {source!r} -> {output!r}   [{reference}]")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    for target in ("es", "en"):
        if not offline.installed(target):
            offline.download(target)
    measure("actual", offline.translate)
    translator, source, output = offline._load("es")
    for text in ("Last updated 2 hours ago", "Latest version", "Ultimately, only you can decide."):
        tokens = source.encode(text, out_type=str) + ["</s>"]
        for replace in (True, False):
            found = translator.translate_batch([tokens], beam_size=4, replace_unknowns=replace)[0]
            print(f"fichas {replace} {text!r}: {found.hypotheses[0]} -> {output.decode(found.hypotheses[0])!r}")
    for piece in ("▁Ú", "Ú", "▁É", "▁Á", "▁Í", "▁Ó", "▁¿", "▁¡"):
        print(f"pieza {piece!r}: id {output.piece_to_id(piece)} (desconocida: {output.unk_id()})")


if __name__ == "__main__":
    main()
