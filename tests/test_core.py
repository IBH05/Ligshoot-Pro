"""Pruebas de la lógica sin interfaz."""

import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import capture, imaging, library, translator  # noqa: E402
from core.settings import Settings  # noqa: E402


def noise(h=120, w=160):
    return np.random.default_rng(1).integers(0, 255, (h, w, 3), dtype=np.uint8)


class TempDirCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)


class TestSettings(TempDirCase):
    def test_persists(self):
        path = self.dir / "s.json"
        Settings(path).set("theme", "light")
        self.assertEqual(Settings(path).get("theme"), "light")

    def test_corrupt_or_wrong_types_fall_back(self):
        path = self.dir / "s.json"
        path.write_text("{not json", encoding="utf-8")
        with self.assertLogs("core.settings", "WARNING"):
            self.assertEqual(Settings(path).get("stroke"), 4)
        path.write_text('{"stroke": "grueso", "theme": "dark"}', encoding="utf-8")
        settings = Settings(path)
        self.assertEqual(settings.get("stroke"), 4)
        self.assertEqual(settings.get("theme"), "dark")

    def test_unknown_key_is_rejected(self):
        with self.assertRaises(KeyError):
            Settings(self.dir / "s.json").set("nope", 1)


class TestLibrary(TempDirCase):
    def test_round_trip_with_unicode_path(self):
        image = noise()
        path = library.write_image(self.dir / "año ñandú" / "captura.png", image)
        self.assertTrue(np.array_equal(library.read_image(path), image))

    def test_missing_extension_becomes_png(self):
        self.assertEqual(library.write_image(self.dir / "a", noise()).suffix, ".png")

    def test_edited_path_never_overwrites(self):
        source = self.dir / "quicksnap_1.png"
        first = library.edited_path(source, self.dir)
        self.assertNotEqual(first, source)
        first.write_bytes(b"x")
        self.assertNotEqual(library.edited_path(source, self.dir), first)

    def test_listing_filters(self):
        library.write_image(self.dir / "uno.png", noise())
        library.write_image(self.dir / "dos.jpg", noise())
        (self.dir / "notas.txt").write_text("x")
        self.assertEqual(len(library.list_images(self.dir)), 2)
        self.assertEqual(len(library.list_images(self.dir, "UNO")), 1)
        self.assertEqual(library.list_images(self.dir / "no-existe"), [])

    def test_unreadable_image(self):
        bad = self.dir / "roto.png"
        bad.write_bytes(b"")
        self.assertIsNone(library.read_image(bad))


class TestImaging(unittest.TestCase):
    def test_censors_destroy_detail_and_keep_size(self):
        image = noise()
        for effect in (imaging.pixelate, imaging.blur):
            result = effect(image, 12)
            self.assertEqual(result.shape, image.shape)
            self.assertLess(result.std(), image.std() / 3)

    def test_tiny_region(self):
        self.assertEqual(imaging.blur(noise(3, 3), 30).shape, (3, 3, 3))

    def test_inpaint_removes_mark(self):
        image = np.full((60, 60, 3), 200, np.uint8)
        image[25:35, 25:35] = 0
        mask = imaging.lasso_mask(image.shape, [(22, 22), (38, 22), (38, 38), (22, 38)])
        self.assertGreater(imaging.inpaint(image, mask)[25:35, 25:35].min(), 180)

    def test_no_qr(self):
        self.assertEqual(imaging.read_qr(np.full((80, 80, 3), 255, np.uint8)), [])

    def test_crop_is_clamped(self):
        self.assertEqual(capture.crop(noise(), -50, -50, 20, 10).shape, (10, 20, 3))
        self.assertIsNone(capture.crop(noise(), 500, 0, 600, 10))


class TestChunking(unittest.TestCase):
    def test_splits_without_losing_text(self):
        text = "línea de prueba\n" * 40 + "x" * 250
        chunks = translator.chunk_text(text, 100)
        self.assertEqual("".join(chunks), text)
        self.assertTrue(all(len(c) <= 100 for c in chunks))

    def test_empty_needs_no_network(self):
        self.assertEqual(translator.translate("   "), "")


if __name__ == "__main__":
    unittest.main()
