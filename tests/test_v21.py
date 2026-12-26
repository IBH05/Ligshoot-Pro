"""Pruebas de la 2.1: región ajustable, atajos, estilos, traducción y biblioteca."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PyQt6.QtCore import QCoreApplication, QEvent, QPointF, QRect, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from config import MOD_CONTROL, MOD_SHIFT  # noqa: E402
from core import hotkeys, library, translator  # noqa: E402
from core.settings import Settings  # noqa: E402
from main import Controller  # noqa: E402
from ui.editor_window import EditorWindow  # noqa: E402
from ui.hotkey_button import HotkeyButton  # noqa: E402
from ui.library_page import ThumbnailList  # noqa: E402
from ui.overlay import CaptureSession, Countdown, OverlayWindow  # noqa: E402

app = QApplication.instance() or QApplication([])


def white(h=600, w=800):
    return np.full((h, w, 3), 255, np.uint8)


class TempSettings(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.settings = Settings(self.dir / "settings.json")
        self.settings.set("save_dir", str(self.dir))


class TestAdjustableRegion(unittest.TestCase):
    def setUp(self):
        self.session = CaptureSession(white(), (0, 0), [(0, 0, 800, 600)], [],
                                      confirm=True)
        self.result = []
        self.session.captured.connect(self.result.append)
        self.session.press((100, 100))
        self.session.release((300, 200))

    def drag(self, start, end):
        self.session.press(start)
        self.session.move(end)
        self.session.release(end)

    def test_release_waits_for_confirmation(self):
        self.assertEqual(self.result, [])
        self.assertEqual(self.session.region, QRect(100, 100, 201, 101))

    def test_move_stays_inside_the_desktop(self):
        self.drag((200, 150), (210, 170))
        self.assertEqual(self.session.region, QRect(110, 120, 201, 101))
        self.drag((200, 150), (-900, -900))
        self.assertEqual(self.session.region, QRect(0, 0, 201, 101))

    def test_resize_with_a_handle(self):
        self.drag((300, 200), (350, 260))
        self.assertEqual(self.session.region, QRect(100, 100, 251, 161))

    def test_nudge_and_choose(self):
        self.session.nudge(10, 0)
        self.session.nudge(0, 9, resize=True)
        self.session.choose("copy")
        self.assertEqual(self.result[0].shape[:2], (110, 201))
        self.assertEqual(self.session.action, "copy")
        self.assertEqual(self.session.taken, QRect(110, 100, 201, 110))

    def test_click_outside_starts_again(self):
        self.drag((500, 400), (600, 500))
        self.assertEqual(self.session.region, QRect(500, 400, 101, 101))

    def test_overlay_keys_and_toolbar(self):
        overlay = OverlayWindow(self.session, self.session.monitors[0],
                                app.primaryScreen())
        overlay.resize(900, 600)    # sin pantalla, la letra sustituta es muy ancha
        self.session.overlays = [overlay]
        overlay.refresh()
        self.assertFalse(overlay.toolbar.isHidden())
        self.assertTrue(overlay.rect().contains(overlay.toolbar.geometry()))
        QTest.keyClick(overlay, Qt.Key.Key_Escape)
        self.assertIsNone(self.session.region)
        self.assertTrue(overlay.toolbar.isHidden())


class TestCountdown(unittest.TestCase):
    def test_cancel_never_captures(self):
        countdown = Countdown(1)
        done, cancelled = [], []
        countdown.finished.connect(lambda: done.append(1))
        countdown.cancelled.connect(lambda: cancelled.append(1))
        countdown.cancel()
        countdown._complete()
        self.assertEqual((done, cancelled), ([], [1]))


class TestController(TempSettings):
    def setUp(self):
        super().setUp()
        self.settings.set("hotkey", "")        # no tocar atajos reales
        self.controller = Controller(app, self.settings)
        self.addCleanup(self.controller.tray.hide)

    def test_chosen_action_saves_and_remembers_region(self):
        session = CaptureSession(white(), (-800, 0), [(-800, 0, 0, 600)], [])
        self.controller.session = session
        session.captured.connect(self.controller._captured)
        session.take(QRect(10, 20, 100, 50), "save")
        self.assertEqual(self.settings.get("last_region"), [-790, 20, 100, 50])
        self.assertEqual(len(library.list_images(self.dir)), 1)
        self.assertEqual(self.controller.editors, [])

    def test_last_region_follows_the_desktop(self):
        self.settings.set("last_region", [-790, 20, 100, 50])
        moved = CaptureSession(white(), (0, 0), [(0, 0, 800, 600)], [])
        self.assertIsNone(self.controller._last_region(moved))
        same = CaptureSession(white(), (-800, 0), [(-800, 0, 0, 600)], [])
        self.assertEqual(self.controller._last_region(same),
                         QRect(10, 20, 100, 50))


class TestHotkeys(unittest.TestCase):
    def test_parse_and_label(self):
        self.assertEqual(hotkeys.label("print"), "Impr Pant")
        self.assertEqual(hotkeys.label("ctrl_shift_s"), "Ctrl + Shift + S")
        self.assertEqual(hotkeys.label("0:120"), "F9")
        for bad in ("", "x", "0:65", f"{MOD_SHIFT}:65", "99:65"):
            self.assertIsNone(hotkeys.parse(bad), bad)

    def test_button_records_and_clears(self):
        button = HotkeyButton("")
        values, states = [], []
        button.recorded.connect(values.append)
        button.recording.connect(states.append)
        button.start()
        QTest.keyClick(button, Qt.Key.Key_Print)
        button.start()
        QTest.keyClick(button, Qt.Key.Key_Delete)
        self.assertEqual(values, ["0:44", ""])
        self.assertEqual(states, [True, False, True, False])
        self.assertTrue(hotkeys.parse(f"{MOD_CONTROL}:65"))


class TestToolStyles(TempSettings):
    def editor(self):
        window = EditorWindow(white(200, 300), self.settings)

        def dispose():
            window._mark_delivered()
            window.close()
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

        self.addCleanup(dispose)
        return window

    def test_each_tool_keeps_its_own_width_and_color(self):
        window = self.editor()
        window.width_slider.setValue(12)
        window._choose_color("#34c759")
        window.select_tool("blur")
        self.assertEqual(window.canvas.style["width"], 4)
        window.width_slider.setValue(9)
        window.select_tool("highlight")
        self.assertEqual(window.canvas.style["color"], "#ffcc00")
        window.select_tool("arrow")
        self.assertEqual(window.canvas.style["width"], 12)
        self.assertEqual(window.canvas.style["color"], "#34c759")

    def test_editing_a_selection_updates_its_tool_only(self):
        window = self.editor()
        window.select_tool("rect")
        window.canvas.press(QPointF(10, 10))
        window.canvas.drag(QPointF(90, 90))
        window.canvas.release()
        window.select_tool("select")
        window.canvas.select(window.canvas.items_list[0])
        window.width_slider.setValue(15)
        profiles = self.settings.get("tool_styles")
        self.assertEqual(profiles["rect"]["width"], 15)
        self.assertNotIn("select", profiles)

    def test_close_after_copy(self):
        self.settings.set("close_after_copy", True)
        window = self.editor()
        window.show()
        window.copy_image()
        self.assertFalse(window.isVisible())


class TestTranslationRetry(unittest.TestCase):
    def test_retries_then_caches(self):
        calls = []

        def flaky(text, _target):
            calls.append(text)
            if len(calls) == 1:
                raise OSError("sin red")
            return text.upper()

        translator._cache.clear()
        with mock.patch.object(translator, "_fetch", flaky), \
                mock.patch.object(translator.time, "sleep"):
            self.assertEqual(translator.translate("hola"), "HOLA")
            self.assertEqual(translator.translate("hola"), "HOLA")
        self.assertEqual(len(calls), 2)


class TestThumbnails(TempSettings):
    def test_loads_in_background_and_keeps_selection(self):
        paths = [library.write_image(self.dir / f"{i}.png", white(60, 80))
                 for i in range(3)]
        view = ThumbnailList()
        view.set_paths(paths)
        view.item(1).setSelected(True)
        deadline = time.time() + 5
        while len(view._cache) < 3 and time.time() < deadline:
            app.processEvents()
            time.sleep(0.01)
        self.assertEqual(len(view._cache), 3)
        view.set_paths(paths)
        self.assertEqual(view.paths(), [str(paths[1])])
        self.assertFalse(view.item(0).icon().isNull())


if __name__ == "__main__":
    unittest.main()
