"""
QuickSnap - Automated Tests for the core (non-GUI) modules.

Run with:
    python -m unittest discover -s tests -v
"""

import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.editor import ImageEditor
from core.history import HistoryManager
from core.translator import Translator
from core.commands import (
    CropCommand,
    DrawCommand,
    NumberMarkerCommand,
    PixelateCommand,
    RegionEditCommand,
    ReplaceImageCommand,
)


class TestHistoryManager(unittest.TestCase):
    def setUp(self):
        self.history = HistoryManager(max_size=3)
        self.initial = np.zeros((10, 10, 3), dtype=np.uint8)
        self.history.reset(self.initial)

    def test_initial_state(self):
        self.assertFalse(self.history.can_undo())
        self.assertFalse(self.history.can_redo())

    def test_undo_restores_previous_state(self):
        changed = self.initial.copy()
        changed[:] = 255
        self.history.push(changed)

        restored = self.history.undo()
        self.assertIsNotNone(restored)
        self.assertTrue(np.array_equal(restored, self.initial))
        self.assertTrue(self.history.can_redo())

    def test_redo_restores_changed_state(self):
        changed = self.initial.copy()
        changed[:] = 255
        self.history.push(changed)
        self.history.undo()

        restored = self.history.redo()
        self.assertIsNotNone(restored)
        self.assertTrue(np.array_equal(restored, changed))

    def test_push_clears_redo(self):
        changed = self.initial.copy()
        changed[:] = 100
        self.history.push(changed)
        self.history.undo()
        self.assertTrue(self.history.can_redo())

        self.history.push(self.initial.copy())
        self.assertFalse(self.history.can_redo())

    def test_stack_limit(self):
        for i in range(5):
            img = np.full((10, 10, 3), i * 10, dtype=np.uint8)
            self.history.push(img)
        self.assertLessEqual(len(self.history.undo_stack), 3)

    def test_undo_empty_returns_none(self):
        self.assertIsNone(self.history.undo())
        self.assertIsNone(self.history.redo())


class TestImageEditor(unittest.TestCase):
    def setUp(self):
        self.image = np.zeros((100, 100, 3), dtype=np.uint8)
        self.editor = ImageEditor(self.image)
        self.editor.color = "#ff0000"
        self.editor.pen_width = 3

    def test_hex_conversions(self):
        self.assertEqual(self.editor.hex_to_bgr("#ff8000"), (0, 128, 255))
        self.assertEqual(self.editor.hex_to_rgb("#ff8000"), (255, 128, 0))

    def test_draw_arrow_modifies_image(self):
        result = self.editor.draw_arrow(self.editor.current_image, (10, 10), (90, 90))
        self.assertFalse(np.array_equal(result, self.image))
        self.assertEqual(result.shape, self.image.shape)

    def test_draw_rectangle_modifies_image(self):
        result = self.editor.draw_rectangle(self.editor.current_image, (10, 10), (60, 60))
        self.assertGreater(np.count_nonzero(result), 0)

    def test_blur_region(self):
        noisy = np.random.randint(0, 255, (100, 100, 3), dtype=np.uint8)
        editor = ImageEditor(noisy)
        result = editor.apply_blur(editor.current_image, (10, 10), (50, 50))
        self.assertFalse(np.array_equal(result[10:50, 10:50], noisy[10:50, 10:50]))

    def test_add_text(self):
        result = self.editor.add_text(self.editor.current_image, (10, 10), "Hola")
        self.assertGreater(np.count_nonzero(result), 0)

    def test_get_text_size(self):
        width, height = self.editor.get_text_size("Hola\nMundo")
        self.assertGreater(width, 0)
        self.assertGreater(height, 0)

    def test_empty_text_is_noop(self):
        result = self.editor.add_text(self.editor.current_image, (10, 10), "   ")
        self.assertTrue(np.array_equal(result, self.image))

    def test_erase_with_brush(self):
        filled = np.full((100, 100, 3), 200, dtype=np.uint8)
        editor = ImageEditor(filled)
        result = editor.erase_with_brush(editor.current_image, [(10, 50), (90, 50)])
        self.assertEqual(result.shape, filled.shape)

    def test_erase_with_lasso(self):
        filled = np.full((100, 100, 3), 200, dtype=np.uint8)
        editor = ImageEditor(filled)
        result = editor.erase_with_lasso(
            editor.current_image, [(20, 20), (80, 20), (80, 80), (20, 80)])
        self.assertEqual(result.shape, filled.shape)

    def test_composite_rgba_on_white(self):
        rgba = np.zeros((10, 10, 4), dtype=np.uint8)
        rgba[:, :, :3] = 0
        rgba[:, :, 3] = 0  # fully transparent
        result = self.editor.composite_on_background(rgba, bg_color=(255, 255, 255))
        self.assertTrue(np.all(result == 255))

    def test_reset(self):
        self.editor.draw_rectangle(self.editor.current_image, (1, 1), (50, 50))
        self.assertFalse(np.array_equal(self.editor.current_image, self.image))
        self.assertTrue(np.array_equal(self.editor.reset(), self.image))


class TestCommandPattern(unittest.TestCase):
    def setUp(self):
        self.image = np.zeros((100, 120, 3), dtype=np.uint8)
        self.editor = ImageEditor(self.image)
        self.editor.color = "#ff0000"
        self.editor.pen_width = 3
        self.history = HistoryManager(max_size=5)
        self.history.reset(self.image)

    def test_draw_command_undo_redo(self):
        command = DrawCommand(
            "arrow", {"start": (10, 10), "end": (100, 80)}, self.editor)
        result = self.history.execute_command(command, self.image)
        self.assertFalse(np.array_equal(result, self.image))

        restored = self.history.undo(result)
        self.assertTrue(np.array_equal(restored, self.image))

        redone = self.history.redo(restored)
        self.assertTrue(np.array_equal(redone, result))

    def test_draw_command_memory_is_region_sized(self):
        command = DrawCommand(
            "rectangle", {"start": (5, 5), "end": (40, 40)}, self.editor)
        self.history.execute_command(command, self.image)
        # A small rectangle must not store the full 100x120x3 frame.
        self.assertLess(command.get_memory_size(), self.image.nbytes)

    def test_crop_command_undo_restores_dimensions(self):
        command = CropCommand((10, 10, 90, 70), self.image)
        result = self.history.execute_command(command, self.image)
        self.assertEqual(result.shape[:2], (60, 80))
        restored = self.history.undo(result)
        self.assertEqual(restored.shape, self.image.shape)

    def test_pixelate_command_undo(self):
        noisy = np.random.randint(0, 255, (100, 120, 3), dtype=np.uint8)
        command = PixelateCommand(
            {"start": (10, 10), "end": (70, 70)}, self.editor)
        result = self.history.execute_command(command, noisy)
        self.assertFalse(np.array_equal(result[10:70, 10:70],
                                        noisy[10:70, 10:70]))
        restored = self.history.undo(result)
        self.assertTrue(np.array_equal(restored, noisy))

    def test_number_marker_command_undo(self):
        command = NumberMarkerCommand((50, 50), 3, self.editor)
        result = self.history.execute_command(command, self.image)
        self.assertFalse(np.array_equal(result, self.image))
        restored = self.history.undo(result)
        self.assertTrue(np.array_equal(restored, self.image))

    def test_region_blur_command_undo(self):
        noisy = np.random.randint(
            0, 255, (100, 120, 3), dtype=np.uint8)
        command = RegionEditCommand(
            "blur", {"start": (10, 10), "end": (60, 60)}, self.editor)
        result = self.history.execute_command(command, noisy)
        self.assertFalse(np.array_equal(result, noisy))
        restored = self.history.undo(result)
        self.assertTrue(np.array_equal(restored, noisy))

    def test_replace_image_command(self):
        replacement = np.full((100, 120, 3), 77, dtype=np.uint8)
        command = ReplaceImageCommand(replacement, self.image)
        result = self.history.execute_command(command, self.image)
        self.assertTrue(np.array_equal(result, replacement))
        restored = self.history.undo(result)
        self.assertTrue(np.array_equal(restored, self.image))

    def test_memory_report(self):
        self.history.execute_command(
            DrawCommand("rectangle",
                        {"start": (5, 5), "end": (30, 30)}, self.editor),
            self.image)
        usage = self.history.get_memory_usage_mb()
        self.assertGreater(usage["total_mb"], 0)
        self.assertEqual(usage["undo_count"], 1)


class TestNewEditorTools(unittest.TestCase):
    def setUp(self):
        self.image = np.zeros((100, 100, 3), dtype=np.uint8)
        self.editor = ImageEditor(self.image)

    def test_apply_pixelate(self):
        noisy = np.random.randint(0, 255, (100, 100, 3), dtype=np.uint8)
        editor = ImageEditor(noisy)
        result = editor.apply_pixelate(
            editor.current_image, (10, 10), (60, 60), block_size=8)
        self.assertFalse(np.array_equal(result[10:60, 10:60],
                                        noisy[10:60, 10:60]))

    def test_number_marker_and_counter(self):
        result = self.editor.add_number_marker(
            self.editor.current_image, (50, 50))
        self.assertGreater(np.count_nonzero(result), 0)
        self.assertEqual(self.editor.get_next_number(), 2)
        self.editor.reset_numbering()
        self.assertEqual(self.editor.get_next_number(), 1)

    def test_set_numbering_counter(self):
        self.editor.set_numbering_counter(7)
        self.assertEqual(self.editor.get_next_number(), 7)


class TestTranslatorChunking(unittest.TestCase):
    def setUp(self):
        self.translator = Translator()

    def test_short_text_is_one_chunk(self):
        chunks = self.translator._chunk_text("Hola mundo", max_size=100)
        self.assertEqual(chunks, ["Hola mundo"])

    def test_long_text_is_split(self):
        text = ("Una frase corta. " * 50).strip()
        chunks = self.translator._chunk_text(text, max_size=100)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 100 for chunk in chunks))

    def test_empty_translation(self):
        result = self.translator.translate("", target="es")
        self.assertTrue(result["success"])
        self.assertEqual(result["translated"], "")


if __name__ == "__main__":
    unittest.main()
