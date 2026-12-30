"""Traducción avanzada sin el modelo: reparto, términos, descarga y qué pasa si falla."""

import hashlib
import http.server
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "motor")]

from PyQt6.QtWidgets import QApplication  # noqa: E402

import motor  # noqa: E402
from core import advanced_translation as advanced, image_translation  # noqa: E402

app = QApplication.instance() or QApplication([])


class FakeServer:
    """Contesta «ES <texto>»; lo que lleve «divaga» sale larguísimo y «cae» falla."""

    def __init__(self):
        self.asked = []

    def ask(self, content, limit, timeout):
        text = content.rsplit("\n\n", 1)[1]
        self.asked.append(content)
        if "cae" in text:
            raise OSError("sin respuesta")
        return "bla " * 200 if "divaga" in text else "ES " + text


class TranslateTest(unittest.TestCase):
    def setUp(self):
        advanced._cache.clear()
        self.server = FakeServer()
        patch = mock.patch.object(advanced, "_running", return_value=self.server)
        self.running = patch.start()
        self.addCleanup(patch.stop)

    def test_keeps_the_order_and_translates_repeated_text_once(self):
        texts = ["one thing", "two things", "one thing", "three things", "four", "five", "six"]
        self.assertEqual(advanced.translate(texts), ["ES " + text for text in texts])
        self.assertEqual(len(self.server.asked), 6)
        advanced.translate(texts)       # ya lo sabe
        self.assertEqual(len(self.server.asked), 6)

    def test_labels_and_text_already_translated_do_not_open_the_model(self):
        self.assertEqual(
            advanced.translate(["Settings", "SAVE", "La reunión es el lunes por la tarde"]),
            ["Configuración", "GUARDAR", "La reunión es el lunes por la tarde"])
        self.running.assert_not_called()

    def test_failures_and_rambling_are_reported_as_missing(self):
        self.assertEqual(advanced.translate(["good text", "divaga now", "cae now"]),
                         ["ES good text", None, None])

    def test_without_time_left_nothing_is_asked(self):
        self.assertEqual(advanced.translate(["some text"], budget=0), [None])
        self.assertEqual(self.server.asked, [])

    def test_long_paragraphs_are_split_between_sentences(self):
        text = " ".join(f"This is the sentence number {i}." for i in range(60))
        pieces = advanced._pieces(text)
        self.assertEqual(" ".join(pieces), text)
        self.assertTrue(all(len(p) <= advanced.MAX_CHARS and p.endswith(".") for p in pieces))
        self.assertEqual("".join(advanced._pieces("x" * 1500)), "x" * 1500)

    def test_terms_only_appear_in_their_context(self):
        self.assertIn("compilación", advanced.prompt("The build is broken again", "es"))
        for text in ("They want to build a new hospital", "He pushed the door and went in",
                     "The company will release its results", "A car crash"):
            self.assertNotIn("Reference", advanced.prompt(text, "es"), text)

    def test_languages_that_look_like_spanish_are_told_apart(self):
        for text, language in (
                ("Vous n'avez pas les droits nécessaires pour ouvrir ce dossier.", "fr"),
                ("Não foi possível concluir a instalação do seu programa.", "pt"),
                ("La spedizione è gratuita per gli ordini superiori a 30 euro.", "it"),
                ("El envío es gratuito para los pedidos de más de 30 euros.", "es"),
                ("The order is on the way to your house.", "en"), ("OK", "")):
            self.assertEqual(advanced.language_of(text), language, text)


class SetupTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        patch = mock.patch.object(advanced, "folder", return_value=self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def test_small_computers_get_the_light_model(self):
        self.assertEqual(advanced.size_for(4096), "ligero")
        self.assertEqual(advanced.size_for(8100), "normal")     # 8 GB nunca se ven enteros
        self.assertEqual(advanced.size_for(16384), "normal")

    def test_a_cut_download_continues_and_is_verified(self):
        data = os.urandom(3 << 20)
        ranges = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                start = self.headers.get("Range")
                ranges.append(start)
                begin = int(start[6:-1]) if start else 0
                self.send_response(206 if start else 200)
                self.end_headers()
                self.wfile.write(data[begin:])

            def log_message(self, *_):
                pass

        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}/m"
            target = self.folder / "m.gguf"
            (self.folder / "m.gguf.part").write_bytes(data[:1 << 20])
            sizes = []
            with mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1"}):
                advanced._fetch(url, hashlib.sha256(data).hexdigest(), len(data), target, sizes.append)
                self.assertEqual(target.read_bytes(), data)
                self.assertEqual((ranges, sum(sizes)), ([f"bytes={1 << 20}-"], len(data)))
                with self.assertRaisesRegex(RuntimeError, "no es el esperado"):
                    advanced._fetch(url, "0" * 64, len(data), self.folder / "otro", sizes.append)
            self.assertFalse((self.folder / "otro").exists())
            server.shutdown()

    def test_only_the_server_is_unpacked(self):
        package = self.folder / "p.zip"
        with zipfile.ZipFile(package, "w") as archive:
            for name in ("llama-server.exe", "llama.dll", "ggml-vulkan.dll", "llama-bench.exe",
                         "../fuera.dll", "LICENSE"):
                archive.writestr(name, b"x")
        advanced._unpack(package, self.folder / "programa")
        self.assertEqual(sorted(p.name for p in (self.folder / "programa").iterdir()),
                         ["LICENSE", "ggml-vulkan.dll", "llama-server.exe", "llama.dll"])

    def test_the_fastest_setup_that_translates_well_is_kept(self):
        times = {"Vulkan0": None, "Vulkan1": 0.5}      # la primera tarjeta falla
        with mock.patch.object(advanced, "graphics", return_value=list(times)), \
                mock.patch.object(advanced, "installed_size", return_value="normal"), \
                mock.patch.object(advanced, "_time_setup",
                                  lambda _size, setup: times[setup["gpu"]] if "gpu" in setup else 3.0):
            self.assertEqual(advanced.tune(), {"gpu": "Vulkan1"})
            self.assertEqual(advanced.tuned()["setup"], {"gpu": "Vulkan1"})

    def test_a_card_that_stops_working_is_forgotten(self):
        (self.folder / "ajuste.json").write_text(json.dumps({
            "runtime": advanced.RUNTIME_TAG, "model": advanced._model_file("normal").name,
            "setup": {"gpu": "Vulkan0"}, "seconds": 1}), encoding="utf-8")
        used = []

        def start(_size, setup, *_):
            used.append(setup)
            raise RuntimeError("no arranca")

        with mock.patch.object(advanced, "installed_size", return_value="normal"), \
                mock.patch.object(advanced, "memory_mb", return_value=(16000, 9000)), \
                mock.patch.object(advanced, "_start", start):
            for _ in range(2):
                with self.assertRaises(RuntimeError):
                    advanced._running()
        self.assertEqual(used[0], {"gpu": "Vulkan0"})
        self.assertIn("threads", used[1])


class MotorTest(unittest.TestCase):
    def translate(self, texts, found, usual=None, **options):
        blocks = [image_translation.Block([(t, (0, i * 20, 90, 18))]) for i, t in enumerate(texts)]
        notices = []
        with mock.patch.object(advanced, "translate", side_effect=found), \
                mock.patch.object(image_translation.translator, "translate",
                                  side_effect=usual or (lambda text, *_: "U " + text)) as other:
            motor._translate(blocks, "es", options.get("offline", False), {}, notices, True)
        return [b.translation for b in blocks], notices, other

    def test_what_it_cannot_do_goes_to_the_usual_translator(self):
        done, notices, _ = self.translate(["good one", "bad one"], lambda texts, _: ["bien", None])
        self.assertEqual(done, ["bien", "U bad one"])
        self.assertIn("1 párrafo con el traductor de siempre", notices)

    def test_if_it_does_not_start_everything_uses_the_usual_one(self):
        done, notices, _ = self.translate(["good one"], RuntimeError("no hay memoria"))
        self.assertEqual(done, ["U good one"])
        self.assertIn("no hay memoria", notices[0])

    def test_when_it_works_nothing_goes_out(self):
        _, notices, usual = self.translate(["good one"], lambda texts, _: ["bien"])
        usual.assert_not_called()
        self.assertEqual(notices, [])

    def test_offline_keeps_what_was_translated(self):
        done, notices, _ = self.translate(
            ["good one", "bad one"], lambda texts, _: ["bien", None],
            usual=RuntimeError("falta el modelo"), offline=True)
        self.assertEqual(done, ["bien", ""])
        self.assertIn("falta el modelo", notices[0])

    def test_download_reports_and_prepares(self):
        with mock.patch.object(advanced, "supported", return_value=True), \
                mock.patch.object(advanced, "download") as download, \
                mock.patch.object(advanced, "prepare") as prepare:
            motor.handle({"cmd": "download", "target": "advanced"}, b"")
            for _ in range(100):
                if motor._download["target"] is None:
                    break
                time.sleep(0.02)
            download.assert_called_once()
            prepare.assert_called_once()


if __name__ == "__main__":
    unittest.main()
