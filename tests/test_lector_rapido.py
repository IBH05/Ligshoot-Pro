"""El buscador de renglones a 8 bits, los recortes y las cajas de palabras."""

import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import line_places, line_reader, ocr_engine, text_finder  # noqa: E402

READY = ocr_engine.precise_available()
FONTS = ["C:/Windows/Fonts/segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
         "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"]
FONT = next((f for f in FONTS if Path(f).is_file()), None)


def box(x1, y1, x2, y2):
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


class JoinTest(unittest.TestCase):
    def join(self, close, far):
        boxes, scores = text_finder._join(
            (np.array(close, np.float32).reshape(-1, 4, 2), [1] * len(close)),
            (np.array(far, np.float32).reshape(-1, 4, 2), [2] * len(far)), 44)
        return [(*b.min(0).astype(int).tolist(), s) for b, s in zip(boxes, scores)]

    def test_a_title_replaces_its_pieces(self):
        pieces = [box(10, 10, 60, 110), box(70, 40, 90, 60)]
        self.assertEqual(self.join(pieces, [box(5, 5, 400, 115)]), [(5, 5, 2)])

    def test_a_line_touching_the_title_survives(self):
        line = box(10, 105, 300, 125)
        self.assertEqual(self.join([line], [box(5, 5, 400, 118)]), [(10, 105, 1), (5, 5, 2)])

    def test_a_paragraph_is_not_a_title(self):
        lines = [box(10, 10 + 20 * i, 390, 26 + 20 * i) for i in range(4)]
        self.assertEqual(len(self.join(lines, [box(5, 5, 400, 95)])), 4)

    def test_small_boxes_come_only_from_the_close_view(self):
        self.assertEqual(self.join([], [box(5, 5, 90, 20)]), [])


class PlacesTest(unittest.TestCase):
    def test_a_straight_line_is_cut_as_it_is(self):
        image = np.random.default_rng(0).integers(0, 255, (60, 90, 3), np.uint8)
        [part] = line_places.cut(image, np.array([box(10, 20, 80, 40)], np.float32))
        np.testing.assert_array_equal(part, image[20:40, 10:80])

    def test_a_vertical_line_is_laid_down(self):
        image = np.zeros((90, 60, 3), np.uint8)
        [part] = line_places.cut(image, np.array([box(10, 10, 30, 80)], np.float32))
        self.assertEqual(part.shape, (20, 70, 3))

    def test_overlapping_words_share_the_gap(self):
        from rapidocr.ch_ppocr_rec.typings import WordInfo, WordType
        info = WordInfo(words=[list("ab"), list("cd")], word_cols=[[0, 2], [3, 5]],
                        word_types=[WordType.EN_NUM] * 2)
        info.line_txt_len, info.char_confs = 10, [[1, 1], [1, 1]]
        first, second = line_places._spans("ab cd", info, 100)
        self.assertEqual((first[0], second[0]), ("ab", "cd"))
        self.assertLessEqual(first[3], second[2])

    @unittest.skipUnless(READY, "sin RapidOCR")
    def test_same_places_as_rapidocr(self):
        """Renglones rectos, inclinados y verticales: a un píxel como mucho."""
        from rapidocr.cal_rec_boxes import CalRecBoxes
        from rapidocr.ch_ppocr_rec.typings import TextRecOutput
        from rapidocr.ch_ppocr_rec.utils import CTCLabelDecode
        decode = CTCLabelDecode(character=list("abcdefg中文"))
        steps = np.array([[1, 0, 2, 0, 10, 0, 3, 3, 0, 4, 0, 0, 10, 8, 0, 9, 0, 0, 5, 0]])
        rows, words = decode((steps, np.full(steps.shape, .9)), True, wh_ratio_list=[6], max_wh_ratio=7)
        boxes = np.array([box(20, 30, 260, 60), box(300, 10, 325, 240),
                          [[30, 90], [250, 110], [247, 140], [27, 120]]], np.float32)
        image = np.zeros((260, 400, 3), np.uint8)
        parts = line_places.cut(image, boxes)

        def found():
            return TextRecOutput(parts, (rows[0][0],) * 3, (.9,) * 3, tuple(words) * 3, 0)
        ours = line_places.place_words(parts, boxes, found())
        theirs = CalRecBoxes()(parts, boxes, found()).word_results
        for mine, other in zip(ours, theirs, strict=True):
            self.assertEqual([w for w, _, _ in mine], [w for w, _, _ in other])
            for (_, _, a), (_, _, b) in zip(mine, other):
                np.testing.assert_allclose(ocr_engine._box(a), ocr_engine._box(b), atol=2)


@unittest.skipUnless(READY and FONT, "sin RapidOCR o sin letras que dibujar")
class FinderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = ocr_engine._engine()
        if ocr_engine.backend != "openvino":
            raise unittest.SkipTest("sin OpenVINO")

    def test_the_light_models_match_the_ones_in_rapidocr(self):
        self.assertIsInstance(self.engine.text_det, text_finder.TextFinder)
        with mock.patch.object(line_reader, "source", return_value=("", "otro")):
            self.assertFalse(text_finder.available(self.engine.cfg.Det))

    def test_small_letters_on_a_4k_screen(self):
        """Encogida a 1.280 no se encontraba ni la mitad."""
        image = Image.new("RGB", (3840, 2160), "white")
        draw = ImageDraw.Draw(image)
        small, title = ImageFont.truetype(FONT, 13), ImageFont.truetype(FONT, 120)
        draw.text((100, 60), "Configuration", font=title, fill="black")
        for row in range(20):
            draw.text((100 + 900 * (row % 4), 300 + 80 * row), f"Open the settings number {row}",
                      font=small, fill="black")
        lines = [text for text, _ in ocr_engine._rapid_lines(np.array(image))]
        self.assertIn("Configuration", lines)
        self.assertGreaterEqual(sum("settings" in line for line in lines), 19)

    def test_an_empty_big_screen(self):
        self.assertEqual(ocr_engine._rapid_lines(np.full((2160, 3840, 3), 250, np.uint8)), [])

    def test_thin_images_do_not_fail(self):
        for shape in ((9, 400, 3), (400, 9, 3), (1, 1, 3), (20, 3000, 3), (50, 3000, 3), (3000, 50, 3)):
            self.assertEqual(ocr_engine._rapid_lines(np.full(shape, 250, np.uint8), []), [])


if __name__ == "__main__":
    unittest.main()
