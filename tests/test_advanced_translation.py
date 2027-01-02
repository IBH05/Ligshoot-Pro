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

import cv2  # noqa: E402
import numpy as np  # noqa: E402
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

    def test_a_passing_failure_is_retried_and_a_missing_file_is_not(self):
        data = os.urandom(3 << 20)
        replies = [502, "corta", 206]
        ranges, told = [], []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                reply = replies.pop(0)
                begin = int((self.headers.get("Range") or "bytes=0-")[6:-1])
                ranges.append(begin)
                self.send_response(200 if reply == "corta" else reply)
                self.end_headers()
                if reply == "corta":
                    self.wfile.write(data[:2 << 20])
                elif reply == 206:
                    self.wfile.write(data[begin:])

            def log_message(self, *_):
                pass

        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server, \
                mock.patch.object(advanced, "RETRY_AFTER", (0, 0)), \
                mock.patch.dict(os.environ, {"no_proxy": "127.0.0.1"}):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}/m"
            target = self.folder / "m"
            advanced._fetch(url, hashlib.sha256(data).hexdigest(), len(data), target, told.append)
            self.assertEqual(target.read_bytes(), data)
            self.assertEqual((ranges, sum(told)), ([0, 0, 2 << 20], len(data)))
            replies[:] = [404]
            with self.assertRaises(OSError):
                advanced._fetch(url, "0" * 64, 9, self.folder / "otro", told.append)
            self.assertEqual(replies, [])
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
        done, notices, _ = self.translate(["good one", "bad one"], lambda texts, _, advance=None: ["bien", None])
        self.assertEqual(done, ["bien", "U bad one"])
        self.assertIn("1 párrafo con el traductor de siempre", notices)

    def test_if_it_does_not_start_everything_uses_the_usual_one(self):
        done, notices, _ = self.translate(["good one"], RuntimeError("no hay memoria"))
        self.assertEqual(done, ["U good one"])
        self.assertIn("no hay memoria", notices[0])

    def test_when_it_works_nothing_goes_out(self):
        _, notices, usual = self.translate(["good one"], lambda texts, _, advance=None: ["bien"])
        usual.assert_not_called()
        self.assertEqual(notices, [])

    def test_offline_keeps_what_was_translated(self):
        done, notices, _ = self.translate(
            ["good one", "bad one"], lambda texts, _, advance=None: ["bien", None],
            usual=RuntimeError("falta el modelo"), offline=True)
        self.assertEqual(done, ["bien", ""])
        self.assertIn("falta el modelo", notices[0])

    def test_each_translation_is_told_as_it_arrives(self):
        advanced._cache.clear()
        told = []
        with mock.patch.object(advanced, "_running", return_value=FakeServer()):
            found = advanced.translate(["Save", "one thing", "cae now", "one thing"],
                                       advance=lambda i, result, more: told.append((i, result)))
        self.assertEqual(sorted(told, key=lambda t: t[0]), list(enumerate(found)))
        self.assertEqual(told[0], (0, "Guardar"))

    def auto(self, seconds, texts, offline=False, quick=True, usual=None):
        blocks = [image_translation.Block([(t, (0, i * 20, 90, 18))]) for i, t in enumerate(texts)]
        notices = []
        with mock.patch.object(advanced, "estimate", return_value=seconds), \
                mock.patch.object(advanced, "translate", side_effect=lambda t, *_, **__: ["A"] * len(t)), \
                mock.patch.object(motor.offline_translation, "downloaded", lambda code: quick and code == "es"), \
                mock.patch.object(image_translation.translator, "translate", side_effect=usual or (
                    lambda text, _target, offline, _source=None: "\n".join(
                        "local" if offline else "en línea" for _ in text.split("\n")))):
            motor._translate(blocks, "es", offline, {}, notices, "auto")
        return {b.translation for b in blocks}, notices

    def test_automatic_uses_something_quicker_only_for_long_captures(self):
        english, french = ["The order is on the way"] * 3, ["Vous n'avez pas les droits pour ce dossier"]
        self.assertEqual(self.auto(5, english), ({"A"}, []))
        self.assertEqual(self.auto(40, english), ({"local"}, ["Mucho texto: se usó la rápida"]))
        # Ni el francés ni el ruso están descargados.
        self.assertEqual(self.auto(40, french)[0], {"en línea"})
        self.assertEqual(self.auto(40, ["Не удалось подключиться"])[0], {"en línea"})
        self.assertEqual(self.auto(40, english, quick=False)[0], {"en línea"})
        self.assertEqual(self.auto(40, french, offline=True), ({"A"}, []))

    def test_automatic_goes_on_with_the_model_if_there_is_no_connection(self):
        self.assertEqual(self.auto(40, ["Vous n'avez pas les droits pour ce dossier"],
                                   usual=RuntimeError("sin conexión")), ({"A"}, []))

    def two_steps(self, seconds, answer, mode="always", texts=("one thing", "two things", "three things")):
        """Lo que ve la app: cada avance, el resultado, los avisos y si se usó la red."""
        blocks = [image_translation.Block([(t, (10, 10 + i * 40, 180, 22))]) for i, t in enumerate(texts)]
        found = {"segments": [line for b in blocks for line in b.lines], "words": []}
        sent, notices, places = [], [], []

        def usual(text, _target, offline, _source=None):
            places.append(offline)
            return "\n".join("RÁPIDA " + t for t in text.split("\n"))

        progress = motor.Progress(np.full((160, 400, 3), 255, np.uint8), found,
                                  lambda message, _: sent.append(message))
        progress.EVERY = 0
        with mock.patch.object(advanced, "estimate", return_value=seconds), \
                mock.patch.object(advanced, "translate", side_effect=answer), \
                mock.patch.object(motor.offline_translation, "downloaded", lambda code: code == "es"), \
                mock.patch.object(image_translation.translator, "translate", side_effect=usual):
            changed = motor._translate(blocks, "es", False, {}, notices, mode, progress)
        return sent, [b.translation for b in changed], notices, places

    @staticmethod
    def better(texts, _target, advance=None):
        found = ["MEJOR " + text for text in texts]
        for i, text in enumerate(found):
            advance(i, text, False)
        return found

    def test_the_quick_one_is_shown_first_and_then_improved(self):
        for mode in ("always", "auto"):
            sent, final, notices, places = self.two_steps(20, self.better, mode)
            shown = [[line["text"] for line in message["lines"]] for message in sent]
            self.assertEqual(shown[0], ["RÁPIDA one thing", "RÁPIDA two things", "RÁPIDA three things"])
            self.assertEqual(shown[1], ["MEJOR one thing", "RÁPIDA two things", "RÁPIDA three things"])
            self.assertTrue(all(message["usable"] and message["blocks"] for message in sent))
            self.assertEqual([m["done"] for m in sent], [0, 1, 2])
            self.assertEqual(final, ["MEJOR one thing", "MEJOR two things", "MEJOR three things"])
            self.assertEqual(notices, [])
            self.assertEqual(set(places), {True}, "el borrador no sale del equipo")

    def test_what_cannot_be_improved_keeps_the_quick_one(self):
        _, final, notices, places = self.two_steps(20, lambda texts, _, advance: ["MEJOR", None, None])
        self.assertEqual(final, ["MEJOR", "RÁPIDA two things", "RÁPIDA three things"])
        self.assertEqual(notices, ["2 párrafos con la traducción rápida"])
        self.assertEqual(set(places), {True})
        _, final, notices, _ = self.two_steps(20, RuntimeError("no hay memoria"))
        self.assertEqual(len(final), 3)
        self.assertEqual(notices, ["No se usó la traducción avanzada: no hay memoria"])

    def test_what_should_stay_as_it_was_goes_back(self):
        sent, final, _, _ = self.two_steps(20, lambda texts, _, advance: [
            advance(0, texts[0], False), texts[0], "MEJOR", "MEJOR"][1:])
        self.assertEqual([line["text"] for line in sent[1]["lines"]],
                         ["one thing", "RÁPIDA two things", "RÁPIDA three things"])
        self.assertEqual(final, ["MEJOR", "MEJOR"])

    def test_there_is_no_first_step_when_it_is_not_worth_it(self):
        self.assertFalse(any(m["usable"] for m in self.two_steps(1, self.better)[0]))
        # El francés no está descargado.
        french = ("Vous n'avez pas les droits pour ce dossier",) * 2
        self.assertFalse(any(m["usable"] for m in self.two_steps(20, self.better, texts=french)[0]))

    def test_automatic_does_not_improve_endless_text(self):
        sent, final, notices, _ = self.two_steps(200, self.better, "auto")
        self.assertEqual((len(sent), final[0]), (1, "RÁPIDA one thing"))
        self.assertEqual(notices, ["Mucho texto: se usó la rápida"])

    def test_the_estimate_follows_what_was_measured_here(self):
        advanced._cache.clear()
        with mock.patch.object(advanced, "tuned", return_value={"seconds": 2.0}):
            self.assertAlmostEqual(advanced.estimate(advanced._SAMPLE, "es"), 2.0)
            self.assertAlmostEqual(advanced.estimate(advanced._SAMPLE * 3, "es"), 2.0)
            self.assertEqual(advanced.estimate(["Save"], "es"), 0)

    def test_a_batch_is_shown_whole(self):
        def shown(text, count=20):
            blocks = [image_translation.Block([(f"{i} {text}", (0, i * 20, 90, 18))])
                      for i in range(count)]
            seen = []
            with mock.patch.object(image_translation.translator, "translate",
                                   side_effect=lambda text, *_: "\n".join("ES " + t for t in text.split("\n"))):
                image_translation.translate_blocks(
                    blocks, "es", True,
                    progress=lambda ready, done, total: seen.append((len(ready), done, total)))
            return seen

        self.assertEqual(shown("The garden is closed for repairs. " * 5), [(8, 8, 20), (16, 16, 20), (20, 20, 20)])
        # Las etiquetas cortas van juntas: por separado no llenan el traductor.
        self.assertEqual(shown("The garden is closed"), [(20, 20, 20)])

    def test_cancelling_does_not_wait_and_keeps_what_was_done(self):
        """Con un servidor de verdad que tarda: se corta la conexión."""
        advanced._cache.clear()
        dropped, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                asked = self.rfile.read(int(self.headers["Content-Length"])).decode()
                if "slow" in asked:
                    self.connection.settimeout(10)
                    if self.connection.recv(1) == b"":     # colgaron
                        dropped.set()
                    return
                body = json.dumps({"choices": [{"message": {"content": "hecho"}, "finish_reason": "stop"}]})
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *_):
                pass

        stop = threading.Event()
        motor.stopping.listen(stop)
        self.addCleanup(motor.stopping.listen, None)
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http_server:
            threading.Thread(target=http_server.serve_forever, daemon=True).start()
            server = advanced.Server.__new__(advanced.Server)
            server.port, server._key, server._asking = http_server.server_port, "x", set()
            with mock.patch.object(advanced, "_running", return_value=server):
                begun = time.monotonic()
                with self.assertRaises(motor.stopping.Stopped):
                    advanced.translate(["quick one", *(f"slow {i}" for i in range(9))],
                                       advance=lambda *_: stop.set())
                self.assertLess(time.monotonic() - begun, 3)
                self.assertTrue(dropped.wait(3), "el servidor debe notar que ya no se espera")
                stop.clear()
                self.assertEqual(advanced.translate(["quick one", "another"]), ["hecho", "hecho"])
            http_server.shutdown()

    def test_progress_sends_only_what_changed(self):
        base = np.full((200, 400, 3), 255, np.uint8)
        blocks = []
        for i in range(3):
            cv2.putText(base, "Hello garden", (20, 40 + 60 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2)
            blocks.append(image_translation.Block([("Hello garden", (18, 20 + 60 * i, 190, 26))]))
            blocks[-1].translation = "Hola jardín"
        sent = []
        progress = motor.Progress(base, {"segments": [], "words": []},
                                  lambda message, data: sent.append((message, data)))
        progress(blocks[:1], 1, 3)
        progress(blocks[:2], 2, 3)      # demasiado pronto
        self.assertEqual(len(sent), 1)
        progress.last = 0
        progress(blocks[:2], 2, 3)
        progress.last = 0
        progress(blocks, 3, 3)          # detrás va el resultado entero
        self.assertEqual([(m["done"], m["total"]) for m, _ in sent], [(1, 3), (2, 3)])
        shown = base.copy()
        for message, data in sent:
            x, y, w, h = (message[k] for k in ("x", "y", "width", "height"))
            self.assertLess(h, 60)
            shown[y:y + h, x:x + w] = np.frombuffer(data, np.uint8).reshape(h, w, 4)[:, :, 2::-1]
        self.assertTrue((shown == motor.translate_render.render(base, blocks[:2])).all())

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
