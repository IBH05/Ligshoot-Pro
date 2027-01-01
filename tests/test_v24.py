"""Pruebas de regresión de la 2.4: casos límite encontrados en la revisión."""

import io
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from PyQt6.QtCore import QPoint, QPointF, Qt  # noqa: E402

from test_v22 import OverlayCase, app, white  # noqa: E402  (prepara sys.path)

from core import (  # noqa: E402
    image_translation, island, library, ocr_engine, offline_translation,
    privacy, translator,
)
from core.settings import Settings  # noqa: E402
from main import Controller  # noqa: E402
from ui.canvas import Canvas  # noqa: E402
from ui.editor_window import EditorWindow  # noqa: E402
from ui.items import Annotation  # noqa: E402
from ui.text_bar import find_action  # noqa: E402


class TestEdges(unittest.TestCase):
    def test_eyedropper_on_the_very_edge(self):
        canvas = Canvas(white(50, 80))
        canvas.set_tool("eyedropper")
        picked = []
        canvas.color_picked.connect(picked.append)
        for point in ((80, 50), (80, 10), (10, 50), (0, 0)):
            canvas.press(QPointF(*point))
        self.assertEqual(picked, ["#ffffff"] * 4)


class TestControllerNeverGetsStuck(unittest.TestCase):
    def test_failure_while_saving_frees_the_next_capture(self):
        with tempfile.TemporaryDirectory() as folder:
            settings = Settings(Path(folder) / "s.json")
            settings.set("save_dir", folder)
            settings.set("hotkey", "")
            settings.set("after_capture", "save")
            controller = Controller(app, settings)
            self.addCleanup(controller.tray.hide)
            controller._busy = True
            with mock.patch.object(library, "write_image",
                                   side_effect=ValueError("codificador")), \
                    mock.patch.object(controller, "open_editor"), \
                    self.assertLogs("quicksnap", "ERROR"):
                controller._captured(white(20, 20))
            self.assertFalse(controller._busy)


class SlowOcr(OverlayCase):
    """Un OCR que no responde hasta que la prueba lo permite."""

    def setUp(self):
        super().setUp()
        self.gate = threading.Event()
        line = ("ana@ejemplo.com", (20, 20, 130, 18))

        def recognize(*_args, **_kwargs):
            self.gate.wait(5)
            return {"text": line[0], "boxes": [line[1]], "segments": [line], "words": [line]}

        patcher = mock.patch.object(ocr_engine, "recognize", recognize)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.gate.set)

    def finish(self):
        self.gate.set()
        deadline = time.time() + 5
        while getattr(self.tools.canvas, "busy", False) and time.time() < deadline:
            app.processEvents()
            time.sleep(0.01)


class TestNothingLeavesWhileCensoring(SlowOcr):
    def test_capture_waits_until_the_data_is_covered(self):
        control = Qt.KeyboardModifier.ControlModifier
        self.key(Qt.Key.Key_H, control)
        self.key(Qt.Key.Key_C, control)
        self.key(Qt.Key.Key_Return)
        self.assertEqual(self.result, [])
        self.finish()
        self.key(Qt.Key.Key_C, control)
        self.assertEqual(len(self.result), 1)
        self.assertEqual([k for k, _ in self.session.items], ["redact"])

    def test_cancelling_is_always_allowed(self):
        self.key(Qt.Key.Key_H, Qt.KeyboardModifier.ControlModifier)
        cancelled = []
        self.session.cancelled.connect(lambda: cancelled.append(1))
        self.tools.run("cancel")
        self.assertEqual(cancelled, [1])

    def test_editor_does_not_export_half_censored(self):
        with tempfile.TemporaryDirectory() as folder:
            self.settings.set("save_dir", folder)
            editor = EditorWindow(white(100, 200), self.settings)
            app.clipboard().clear()
            editor.censor_data()
            editor.copy_image()
            self.assertTrue(app.clipboard().image().isNull())
            self.assertFalse(editor._write(Path(folder) / "a.png"))
            self.gate.set()
            deadline = time.time() + 5
            while editor.canvas.busy and time.time() < deadline:
                app.processEvents()
                time.sleep(0.01)
            editor.copy_image()
            self.assertFalse(app.clipboard().image().isNull())
            editor._mark_delivered()
            editor.close()


class TestLabelledSecrets(unittest.TestCase):
    def test_value_beside_its_label_is_covered(self):
        segments = [("Contraseña:", (10, 10, 90, 16)), ("hunter2", (200, 11, 60, 16)),
                    ("Usuario:", (10, 50, 70, 16)), ("ana", (200, 51, 30, 16))]
        self.assertEqual(privacy.sensitive_boxes(segments), [(200, 11, 60, 16)])


class TestUsability(OverlayCase):
    def test_inline_text_stays_visible_in_a_small_region(self):
        canvas = Canvas(white(60, 100))
        canvas.resize(100, 60)
        canvas.set_tool("text")
        canvas.press(QPointF(90, 50))
        editor = canvas._editor
        self.assertTrue(canvas.viewport().rect().contains(editor.geometry()))
        canvas.commit_text(False)

    def test_screen_point_is_where_the_region_was(self):
        screen = app.primaryScreen()
        area, ratio = screen.geometry(), screen.devicePixelRatio()
        self.assertEqual(self.session.screen_point(self.session.region.topLeft()),
                         (area.x() + int(100 / ratio), area.y() + int(100 / ratio)))


class TestLibrarySearch(unittest.TestCase):
    def test_finds_by_the_date_shown(self):
        with tempfile.TemporaryDirectory() as folder:
            path = library.write_image(Path(folder) / "a.png", white(5, 5))
            shown = time.strftime("%d/%m/%Y", time.localtime(path.stat().st_mtime))
            self.assertEqual(library.list_images(folder, shown), [path])
            self.assertEqual(library.list_images(folder, "01/01/1999"), [])


class TestLocalModel(unittest.TestCase):
    def test_lines_and_sentences_keep_their_place(self):
        class Pieces:
            def encode(self, text, out_type=str):
                return [text]

            def decode(self, tokens):
                return tokens[0].upper()

        class Model:
            def translate_batch(self, batch, **_options):
                return [mock.Mock(result=lambda each=tokens: mock.Mock(hypotheses=[each[:-1]]))
                        for tokens in batch]

        with mock.patch.object(offline_translation, "_load",
                               lambda t: (Model(), Pieces(), Pieces())):
            self.assertEqual(offline_translation.translate("one. Two.\n\nthree"),
                             "ONE. TWO.\n\nTHREE")

    def test_leaves_alone_what_is_already_translated(self):
        spanish = ["Configuración de la cuenta", "Guardar cambios",
                   "¿Seguro que deseas eliminar 24 archivos?",
                   "C:\\Users\\demo", "12:45"]
        self.assertEqual(offline_translation._pending(spanish, "es"), [False] * 5)
        english = ["Account settings", "Save changes",
                   "Are you sure you want to delete the files?", "C:\\Users"]
        self.assertEqual(offline_translation._pending(english, "es"),
                         [True, True, True, False])

    def test_same_image_is_read_once(self):
        calls = []
        with mock.patch.object(ocr_engine, "_rapid_lines",
                               lambda image, words=None: calls.append(1) or []):
            image = white(31, 47)
            ocr_engine.recognize(image)
            ocr_engine.recognize(image.copy())
        self.assertEqual(len(calls), 1)

    def test_damaged_download_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {"QUICKSNAP_DATA_DIR": folder}), \
                mock.patch("urllib.request.urlopen",
                           lambda *a, **k: io.BytesIO(b"otra cosa")):
            with self.assertRaises(RuntimeError):
                offline_translation.download("es")
            self.assertFalse(offline_translation.installed("es"))
            self.assertFalse(list(Path(folder).rglob("*.bin")))


SENTENCE = ("Hola mundo cruel", (20, 20, 150, 20))
WORDS = [("Hola", (20, 20, 40, 20)), ("mundo", (66, 20, 52, 20)),
         ("cruel", (124, 20, 46, 20))]


class TestSelectOnImage(OverlayCase):
    """El texto se selecciona sobre la propia captura, sin panel aparte."""

    def setUp(self):
        super().setUp()
        result = {"text": SENTENCE[0], "boxes": [SENTENCE[1]],
                  "segments": [SENTENCE], "words": WORDS}
        patcher = mock.patch.object(ocr_engine, "recognize",
                                    lambda *a, **k: result)
        patcher.start()
        self.addCleanup(patcher.stop)
        app.clipboard().clear()
        self.key(Qt.Key.Key_T, Qt.KeyboardModifier.ControlModifier)
        deadline = time.time() + 5
        while self.tools.canvas.reading and time.time() < deadline:
            app.processEvents()
            time.sleep(0.01)
        self.canvas = self.tools.canvas

    def drag_text(self, start, end):
        self.canvas.press(QPointF(*start))
        self.canvas.drag(QPointF(*end))
        self.canvas.release()

    def test_drag_selects_and_ctrl_c_copies_text_not_image(self):
        self.drag_text((66, 30), (170, 30))
        self.key(Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(app.clipboard().text(), "mundo cruel")
        self.assertEqual(self.result, [])      # la captura sigue abierta

    def test_double_click_word_then_line_and_select_all(self):
        self.canvas.double_click_text(QPointF(90, 30))
        self.assertEqual(self.canvas.selected_text(), "mundo")
        self.canvas.double_click_text(QPointF(90, 30))
        self.assertEqual(self.canvas.selected_text(), SENTENCE[0])
        self.canvas.escape()
        self.assertEqual(self.canvas.selected_text(), "")
        self.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.canvas.selected_text(), SENTENCE[0])

    def test_censored_text_cannot_be_selected(self):
        data = {"color": "#000000", "width": 4, "filled": True,
                "font_size": 20, "points": [(60, 15), (120, 45)]}
        self.canvas.attach(Annotation("redact", data, self.canvas.source))
        self.assertEqual(self.canvas.all_text(), "Hola cruel")

    def test_translation_is_selectable_where_it_is_drawn(self):
        with mock.patch.object(translator, "translate",
                               lambda *a: "Adiós planeta"):
            self.tools.translate()
            deadline = time.time() + 5
            while self.canvas.busy and time.time() < deadline:
                app.processEvents()
                time.sleep(0.01)
        self.assertEqual(self.canvas.tool, "textsel")
        self.assertEqual(self.canvas.all_text(), "Adiós planeta")
        self.tools.translate()                  # original
        self.assertEqual(self.canvas.all_text(), SENTENCE[0])


class TestParagraphs(unittest.TestCase):
    def test_a_title_is_not_merged_with_the_text_below(self):
        blocks = image_translation.group_blocks([
            ("Your subscription expires soon", (19, 88, 444, 38)),
            ("Please update your payment method before the end of the month to keep",
             (18, 137, 519, 30)),
            ("access to all your files and shared folders.", (19, 163, 295, 25))])
        self.assertEqual([len(b.lines) for b in blocks], [1, 2])


class TestReadAhead(OverlayCase):
    """Marcar la región basta para poder seleccionar su texto."""

    def setUp(self):
        super().setUp()
        self.calls = []

        def recognize(*_args, **_kwargs):
            self.calls.append(1)
            return {"text": SENTENCE[0], "boxes": [SENTENCE[1]],
                    "segments": [SENTENCE], "words": WORDS}

        patcher = mock.patch.object(ocr_engine, "recognize", recognize)
        patcher.start()
        self.addCleanup(patcher.stop)
        app.clipboard().clear()
        self.settings.set("ocr_prefetch", True)
        self.addCleanup(self.session.cancel)    # sin lecturas pendientes
        self.session._update()
        self.wait_for(lambda: self.session.ready_text() is not None)
        self.corner = self.session.region.topLeft()

    def wait_for(self, condition):
        deadline = time.time() + 5
        while not condition() and time.time() < deadline:
            app.processEvents()
            time.sleep(0.01)
        self.assertTrue(condition())

    def at(self, x, y):
        return (self.corner.x() + x, self.corner.y() + y)

    def test_dragging_over_a_word_selects_without_pressing_anything(self):
        self.session.press(self.at(66, 30))
        self.session.move(self.at(170, 30))
        self.session.release(self.at(170, 30))
        canvas = self.tools.canvas
        self.assertEqual(canvas.tool, "textsel")
        self.assertEqual(canvas.selected_text(), "mundo cruel")
        self.key(Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(app.clipboard().text(), "mundo cruel")
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.result, [])

    def test_dragging_elsewhere_still_moves_the_region(self):
        before = self.session.region.topLeft()
        start = self.at(30, self.session.region.height() - 20)
        self.session.press(start)
        self.session.move((start[0] + 15, start[1] + 10))
        self.session.release((start[0] + 15, start[1] + 10))
        self.assertIsNone(self.tools.canvas)
        self.assertEqual(self.session.region.topLeft() - before, QPoint(15, 10))
        self.assertIsNone(self.session.ready_text(), "era de la región anterior")


class TestReadOnce(unittest.TestCase):
    def test_a_request_during_a_read_waits_for_it(self):
        calls, gate = [], threading.Event()

        def slow(image, words=None):
            calls.append(1)
            gate.wait(5)
            return []

        with mock.patch.object(ocr_engine, "_rapid_lines", slow):
            image = white(33, 49)
            threads = [threading.Thread(target=ocr_engine.recognize, args=(image,))
                       for _ in range(2)]
            for thread in threads:
                thread.start()
            gate.set()
            for thread in threads:
                thread.join(5)
        self.assertEqual(len(calls), 1)


class TestSmartActions(unittest.TestCase):
    def test_links_and_emails_are_recognised(self):
        cases = {
            "ddtech.mx/producto/memoria-16gb": "https://ddtech.mx/producto/memoria-16gb",
            "Ver https://example.com/a?b=1.": "https://example.com/a?b=1",
            "escribe a ana@ejemplo.com hoy": "mailto:ana@ejemplo.com",
            "www.google.com": "https://www.google.com",
        }
        for text, url in cases.items():
            self.assertEqual(find_action(text)[1], url)
        for text in ("Hola mundo", "versión 2.7.0", "archivo.exe", "fin.Es tarde", ""):
            self.assertIsNone(find_action(text), text)


class TestIsland(unittest.TestCase):
    def test_started_with_our_pid_and_channel_and_stopped(self):
        process = mock.Mock()
        process.poll.return_value = None
        with mock.patch.object(island, "executable", lambda: Path("isla.exe")), \
                mock.patch.object(island.subprocess, "Popen",
                                  return_value=process) as popen:
            tool = island.Island("QuickSnap-ana")
            tool.set_enabled(True)
            tool.set_enabled(True)
            tool.set_enabled(False)
        self.assertEqual(popen.call_count, 1)
        self.assertEqual(popen.call_args.args[0][1:],
                         ["--host", str(os.getpid()), "--pipe", "QuickSnap-ana"])
        process.terminate.assert_called_once()

    def test_without_the_executable_nothing_breaks(self):
        with mock.patch.object(island, "executable", lambda: None):
            tool = island.Island("x")
            tool.set_enabled(True)
            self.assertFalse(tool.running())


if __name__ == "__main__":
    unittest.main()
