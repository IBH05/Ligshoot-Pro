"""El corrector empaquetado. Se salta si no se ha compilado (corrector/empaquetar.py)."""
import json
import os
import subprocess
import unittest
from pathlib import Path

DIST = Path(__file__).resolve().parents[1] / "corrector" / "dist" / "corrector"
JAVA = DIST / "runtime" / "bin" / ("java.exe" if os.name == "nt" else "java")


@unittest.skipUnless(JAVA.is_file(), "el corrector no está compilado")
class CorrectorTests(unittest.TestCase):
    def ask(self, *requests):
        lines = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in requests)
        done = subprocess.run(
            [str(JAVA), "-Xmx300m", "-XX:+UseSerialGC", "-cp", str(DIST / "lib" / "*"), "Corrector"],
            input=lines.encode(), capture_output=True, timeout=120, check=True)
        return [json.loads(line) for line in done.stdout.decode().splitlines()]

    def test_does_not_damage_names_or_tech_words(self):
        answer, = self.ask({"text": "El deploy falló, avisa a Ligshoot. Manana lo vemos.", "lang": "es"})
        units = "El deploy falló, avisa a Ligshoot. Manana lo vemos.".encode("utf-16-le")
        found = {units[m["from"] * 2:m["to"] * 2].decode("utf-16-le"): m for m in answer["matches"]}
        self.assertNotIn("deploy", found)
        self.assertFalse(found["Ligshoot"]["sure"])
        self.assertEqual(found["Manana"]["replacements"][0], "Mañana")

    def test_finds_mistakes_in_both_languages(self):
        spanish = "Ayer fuimos a el cine. Haber si volvemos el proximo año. 😀 Que estes bien."
        es, en, bad = self.ask(
            {"text": spanish, "lang": "auto"},
            {"text": "I has went to the store and buyed apples.", "lang": "auto"},
            {"text": "a" * 60_000})
        self.assertEqual(es["lang"], "es")
        # Posiciones en UTF-16, como las cuenta la interfaz.
        units = spanish.encode("utf-16-le")
        wrong = {units[m["from"] * 2:m["to"] * 2].decode("utf-16-le"): m["replacements"]
                 for m in es["matches"]}
        self.assertIn("al", wrong["a el"])
        self.assertIn("próximo", wrong["proximo"])
        self.assertIn("estés", wrong["estes"])
        self.assertEqual(en["lang"], "en-US")
        self.assertGreaterEqual(len(en["matches"]), 3)
        self.assertFalse(bad["ok"])


if __name__ == "__main__":
    unittest.main()
