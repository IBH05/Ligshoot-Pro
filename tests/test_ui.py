"""Pruebas de la interfaz (sin mostrar ventanas)."""

import ctypes
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PyQt6.QtCore import QCoreApplication, QEvent, QPointF, QRectF, Qt  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from core import library  # noqa: E402
from core.settings import Settings  # noqa: E402
from ui.canvas import Canvas  # noqa: E402
from ui.editor_window import EditorWindow  # noqa: E402
from ui.overlay import CaptureSession  # noqa: E402
from ui.theme import theme  # noqa: E402

app = QApplication.instance() or QApplication([])


def white(h=200, w=300):
    return np.full((h, w, 3), 255, np.uint8)


def drag(canvas, start, end):
    canvas.press(QPointF(*start))
    canvas.drag(QPointF(*end))
    canvas.release()


class TestCanvas(unittest.TestCase):
    def setUp(self):
        self.canvas = Canvas(white())
        self.stack = self.canvas.undo_stack

    def draw(self, tool, start=(20, 20), end=(120, 90)):
        self.canvas.set_tool(tool)
        drag(self.canvas, start, end)
        return self.canvas.items_list[-1]

    def changed(self):
        return not np.array_equal(self.canvas.render_image(), white())

    def test_every_shape_renders_and_undoes(self):
        for tool in ("arrow", "line", "rect", "ellipse", "pen", "highlight", "redact"):
            with self.subTest(tool):
                self.draw(tool)
                self.assertTrue(self.changed())
                self.stack.undo()
                self.assertFalse(self.changed())
                self.stack.redo()
                self.assertTrue(self.changed())
                self.stack.undo()

    def test_click_without_drag_adds_nothing(self):
        self.canvas.set_tool("rect")
        drag(self.canvas, (10, 10), (10, 10))
        self.assertEqual(self.canvas.items_list, [])

    def test_move_and_resize(self):
        # Un píxel de imagen por píxel lógico, sea cual sea la escala.
        self.canvas.set_zoom(self.canvas.devicePixelRatioF())
        item = self.draw("rect")
        self.canvas.set_tool("select")
        drag(self.canvas, (20, 37), (50, 57))     # borde, lejos de tiradores
        self.assertEqual(item.data["points"][0], (50.0, 40.0))
        drag(self.canvas, (150, 110), (170, 130))       # esquina inferior derecha
        self.assertEqual(item.rect(), QRectF(50, 40, 120, 90))
        self.stack.undo()
        self.stack.undo()
        self.assertEqual(item.rect(), QRectF(20, 20, 100, 70))

    def test_style_changes_merge_into_one_undo(self):
        item = self.draw("rect")
        for width in (6, 8, 10):
            self.canvas.apply_style(width=width)
        self.assertEqual(self.stack.count(), 2)
        self.stack.undo()
        self.assertEqual(item.data["width"], 4)

    def test_delete_and_duplicate(self):
        self.draw("ellipse")
        self.canvas.duplicate_selected()
        self.assertEqual(len(self.canvas.items_list), 2)
        self.canvas.delete_selected()
        self.assertEqual(len(self.canvas.items_list), 1)
        self.stack.undo()
        self.assertEqual(len(self.canvas.items_list), 2)

    def test_step_numbers_follow_undo(self):
        self.canvas.set_tool("step")
        for x in (40, 100):
            self.canvas.press(QPointF(x, 40))
            self.canvas.release()
        self.stack.undo()
        self.assertEqual(self.canvas.next_step_number(), 2)

    def test_crop_moves_annotations_and_restores(self):
        item = self.draw("rect", (100, 100), (140, 130))
        self.canvas.set_tool("crop")
        drag(self.canvas, (50, 60), (250, 180))
        self.canvas.apply_crop()
        self.assertEqual(self.canvas.base.shape, (120, 200, 3))
        self.assertEqual(item.rect().topLeft(), QPointF(50, 40))
        self.stack.undo()
        self.assertEqual(self.canvas.base.shape, (200, 300, 3))
        self.assertEqual(item.rect().topLeft(), QPointF(100, 100))

    def test_magic_eraser_is_undoable(self):
        image = white()
        image[90:110, 140:160] = 0
        canvas = Canvas(image)
        canvas.set_tool("erase")
        drag(canvas, (135, 100), (165, 100))
        self.assertGreater(canvas.base[100, 150].min(), 200)
        canvas.undo_stack.undo()
        self.assertTrue(np.array_equal(canvas.base, image))

    def test_censored_image_hides_secrets_without_annotations(self):
        image = white()
        image[30:60, 30:60] = 0
        canvas = Canvas(image)
        canvas.style["color"] = "#00ff00"
        canvas.set_tool("redact")
        drag(canvas, (20, 20), (80, 80))
        canvas.set_tool("line")
        drag(canvas, (150, 150), (250, 150))
        result = canvas.censored_image()
        self.assertEqual(tuple(result[45, 45]), (0, 255, 0))
        self.assertEqual(tuple(result[150, 200]), (255, 255, 255))
        self.assertTrue(all(i.isVisible() for i in canvas.items_list))

    def test_ocr_highlight_is_never_exported(self):
        self.canvas.text_boxes = [QRectF(10, 10, 100, 40)]
        self.assertFalse(self.changed())

    def test_inline_text(self):
        self.canvas.set_tool("text")
        self.canvas.press(QPointF(20, 20))
        self.canvas._editor.setPlainText("Hola")
        self.canvas.commit_text()
        self.assertEqual(self.canvas.items_list[0].data["text"], "Hola")
        self.stack.undo()
        self.assertEqual(self.canvas.items_list, [])

    def test_cancelled_text_adds_nothing(self):
        self.canvas.set_tool("text")
        self.canvas.press(QPointF(20, 20))
        self.canvas._editor.setPlainText("Hola")
        self.assertTrue(self.canvas.escape())
        self.assertEqual(self.canvas.items_list, [])


class TestEditorWindow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.settings = Settings(self.dir / "settings.json")
        self.settings.set("save_dir", str(self.dir))
        self.source = library.write_image(self.dir / "quicksnap_a.png", white())
        theme.apply("dark")

    def editor(self, **kwargs):
        window = EditorWindow(white(), self.settings, self.source, **kwargs)
        self.addCleanup(self.dispose, window)
        return window

    def dispose(self, window):
        window._mark_delivered()
        window.close()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def test_save_keeps_original_and_tracks_changes(self):
        window = self.editor()
        self.assertFalse(window.has_unsaved_changes())
        window.select_tool("redact")
        drag(window.canvas, (10, 10), (100, 100))
        self.assertTrue(window.has_unsaved_changes())
        self.assertTrue(window.save())
        self.assertFalse(window.has_unsaved_changes())
        self.assertNotEqual(window.save_path, self.source)
        self.assertTrue(np.array_equal(library.read_image(self.source), white()))
        self.assertFalse(np.array_equal(library.read_image(window.save_path), white()))

    def test_unpersisted_image_counts_as_unsaved(self):
        self.assertTrue(self.editor(persisted=False).has_unsaved_changes())

    def test_pdf_export(self):
        window = self.editor()
        target = self.dir / "salida.pdf"
        self.assertTrue(window._write(target))
        self.assertEqual(target.read_bytes()[:4], b"%PDF")

    def test_every_tool_can_be_selected_in_both_themes(self):
        window = self.editor()
        for name in ("light", "dark"):
            theme.apply(name)
            for tool in window.tool_buttons:
                window.select_tool(tool)
                self.assertEqual(window.canvas.tool, tool)


class TestCaptureSelection(unittest.TestCase):
    def session(self):
        # Segundo monitor a la izquierda del principal y una ventana en él.
        session = CaptureSession(
            white(1080, 3840), (-1920, 0),
            [(-1920, 0, 0, 1080), (0, 0, 1920, 1080)],
            [(-1800, 100, -1000, 700)])
        self.result = []
        session.captured.connect(self.result.append)
        return session

    def click(self, session, point, end=None):
        session.press(point)
        session.release(end or point)
        return self.result[-1].shape[:2]

    def test_click_takes_window(self):
        self.assertEqual(self.click(self.session(), (500, 300)), (600, 800))

    def test_click_on_empty_desktop_takes_that_monitor(self):
        self.assertEqual(self.click(self.session(), (2500, 500)), (1080, 1920))

    def test_drag_can_cross_monitors(self):
        shape = self.click(self.session(), (1800, 10), (2100, 110))
        self.assertEqual(shape, (101, 301))


@unittest.skipUnless(sys.platform == "win32", "solo Windows")
class TestGlobalHotkey(unittest.TestCase):
    def test_thread_message_reaches_callback(self):
        from utils.win32 import WM_HOTKEY, GlobalHotkey
        # La plataforma offscreen no usa el bucle de mensajes de Windows,
        # así que se entrega el MSG al filtro directamente.
        from ctypes import wintypes
        calls = []
        hotkey = GlobalHotkey(app, lambda: calls.append(1), hotkey_id=77)
        self.addCleanup(app.removeNativeEventFilter, hotkey)
        message = wintypes.MSG(message=WM_HOTKEY, wParam=77)
        hotkey.nativeEventFilter(b"windows_generic_MSG",
                                 ctypes.addressof(message))
        self.assertEqual(calls, [1])


if __name__ == "__main__":
    unittest.main()
