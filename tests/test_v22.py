"""Pruebas de la 2.2: anotar sobre la captura, OCR, traducción y Lens."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PyQt6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core import lens, library, ocr_engine, offline_translation, translator  # noqa: E402
from core.settings import Settings  # noqa: E402
from main import Controller  # noqa: E402
from ui.overlay import CaptureSession, OverlayWindow  # noqa: E402

app = QApplication.instance() or QApplication([])


def white(h=600, w=900):
    return np.full((h, w, 3), 255, np.uint8)


class OverlayCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.settings = Settings(self.dir / "settings.json")
        # Sin lecturas en segundo plano salvo en las pruebas que las piden.
        self.settings.set("ocr_prefetch", False)
        self.settings.set("save_dir", str(self.dir))
        self.session = CaptureSession(white(), (0, 0), [(0, 0, 900, 600)], [],
                                      confirm=True, settings=self.settings)
        self.result = []
        self.session.captured.connect(self.result.append)
        self.overlay = OverlayWindow(self.session, self.session.monitors[0],
                                     app.primaryScreen())
        self.overlay.resize(900, 600)
        self.overlay.show()
        self.session.overlays = [self.overlay]
        self.session.press((100, 100))
        self.session.release((499, 399))
        self.tools = self.overlay.tools

    def key(self, key, modifiers=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.overlay, key, modifiers)

    def draw(self, start=(20, 20), end=(200, 150)):
        view = self.tools.canvas.viewport()
        QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=QPoint(*start))
        QTest.mouseMove(view, QPoint(*end))
        QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=QPoint(*end))


class TestAnnotateOnCapture(OverlayCase):
    def test_canvas_sits_exactly_on_the_region(self):
        self.key(Qt.Key.Key_R)
        self.assertEqual(self.tools.canvas.geometry(), QRect(100, 100, 400, 300))
        self.assertEqual(self.tools.canvas.mapFromScene(400, 300), QPoint(400, 300))
        self.assertTrue(self.overlay.rect().contains(self.tools.rail.geometry()))

    def test_drawing_is_in_the_captured_image(self):
        self.key(Qt.Key.Key_K)
        self.draw()
        self.key(Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.result[0].shape[:2], (300, 400))
        self.assertEqual(tuple(self.result[0][80, 100]), (17, 17, 17))
        self.assertEqual([kind for kind, _ in self.session.items], ["redact"])
        self.assertTrue(np.array_equal(self.session.base, white(300, 400)))

    def test_region_is_locked_and_escape_goes_back_step_by_step(self):
        self.key(Qt.Key.Key_R)
        self.draw()
        self.session.press((700, 500))
        self.assertEqual(self.session.region, QRect(100, 100, 400, 300))
        for _ in range(3):      # selección, herramienta y aviso
            self.key(Qt.Key.Key_Escape)
        self.assertIsNotNone(self.tools.canvas)
        self.key(Qt.Key.Key_Escape)
        self.assertIsNone(self.tools.canvas)
        self.assertIsNotNone(self.session.region)
        self.key(Qt.Key.Key_Escape)
        self.assertIsNone(self.session.region)

    def test_only_the_active_tool_is_checked(self):
        self.key(Qt.Key.Key_K)
        self.key(Qt.Key.Key_A)
        checked = [n for n, b in self.tools.tool_buttons.items() if b.isChecked()]
        self.assertEqual(checked, ["arrow"])

    def test_wheel_changes_only_that_tool(self):
        self.key(Qt.Key.Key_A)
        self.tools.change_width(1)
        profiles = self.settings.get("tool_styles")
        self.assertEqual(profiles["arrow"]["width"], 5)
        self.assertNotIn("rect", profiles)

    def test_annotated_capture_copies_instead_of_opening_the_editor(self):
        self.settings.set("hotkey", "")
        controller = Controller(app, self.settings)
        self.addCleanup(controller.tray.hide)
        controller.session = self.session
        self.session.captured.connect(controller._captured)
        self.key(Qt.Key.Key_R)
        self.draw()
        self.key(Qt.Key.Key_Return)
        self.assertEqual(controller.editors, [])
        saved = library.read_image(library.list_images(self.dir)[0])
        self.assertFalse(np.array_equal(saved, white(300, 400)))
        self.assertFalse(app.clipboard().image().isNull())

    def test_edit_keeps_annotations_as_objects(self):
        self.settings.set("hotkey", "")
        controller = Controller(app, self.settings)
        self.addCleanup(controller.tray.hide)
        controller.session = self.session
        self.session.captured.connect(controller._captured)
        self.key(Qt.Key.Key_R)
        self.draw()
        self.key(Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
        editor = controller.editors[0]
        self.addCleanup(editor.close)
        self.assertEqual([i.kind for i in editor.canvas.items_list], ["rect"])
        self.assertTrue(np.array_equal(editor.canvas.base, white(300, 400)))
        self.assertFalse(editor.has_unsaved_changes())


class TestOcr(unittest.TestCase):
    def test_fragments_of_a_row_are_joined(self):
        lines = ocr_engine.join_rows([
            ("mundo", (80, 11, 40, 12)), ("abajo", (10, 40, 40, 12)),
            ("Hola", (10, 10, 40, 12))])
        self.assertEqual([t for t, _ in lines], ["Hola  mundo", "abajo"])
        self.assertEqual(lines[0][1], (10, 10, 110, 13))


class TestOfflineFallback(unittest.TestCase):
    def test_used_only_when_online_fails_and_model_exists(self):
        translator._cache.clear()
        with mock.patch.object(translator, "_fetch", side_effect=OSError), \
                mock.patch.object(translator.time, "sleep"), \
                mock.patch.object(offline_translation, "installed", lambda t: t == "es"), \
                mock.patch.object(offline_translation, "translate",
                                  lambda text, target, source=None: "local"), \
                self.assertLogs("core.translator", "WARNING"):
            self.assertEqual(translator.translate("hi", "es"), "local")
            with self.assertRaises(RuntimeError):
                translator.translate("hi", "fr")


class TestLens(unittest.TestCase):
    def test_page_carries_the_image_and_is_deleted(self):
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.dict(os.environ, {"QUICKSNAP_DATA_DIR": folder}):
            page = lens.build_page(white(40, 3000))
            text = page.read_text(encoding="utf-8")
            self.assertIn("lens.google.com/v3/upload", text)
            self.assertIn("encoded_image", text)
            lens.cleanup()
            self.assertFalse(page.exists())


if __name__ == "__main__":
    unittest.main()
