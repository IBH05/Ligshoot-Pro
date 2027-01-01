"""Pruebas de la 2.3: traducir sobre la imagen y censurar datos sensibles."""

import sys
import threading
import time
import unittest
from collections import namedtuple
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PyQt6.QtCore import Qt  # noqa: E402

from test_v22 import OverlayCase, app  # noqa: E402  (prepara también sys.path)

from core import (image_translation, line_reader, ocr_engine, offline_translation, privacy,  # noqa: E402
                  stopping, translator)

Request = namedtuple("Request", "img return_word_box")
LINE = ("Please update your payment method", (20, 20, 250, 18))


def found(*segments):
    return {"text": "\n".join(t for t, _ in segments),
            "boxes": [b for _, b in segments], "segments": list(segments), "words": list(segments)}


class TestBlocks(unittest.TestCase):
    def test_wrapped_paragraph_is_one_block_but_menu_items_are_not(self):
        blocks = image_translation.group_blocks([
            LINE, ("to keep your access.", (20, 41, 150, 18)),
            ("File", (400, 20, 30, 18)), ("Edit", (400, 41, 30, 18))])
        self.assertEqual(sorted(len(b.lines) for b in blocks), [1, 1, 2])

    def test_columns_on_the_same_row_stay_apart(self):
        pieces = [("Name", (10, 10, 50, 16)), ("Total", (300, 10, 50, 16))]
        self.assertEqual(len(ocr_engine.join_rows(pieces)), 1)
        self.assertEqual(len(ocr_engine.join_rows(pieces, max_gap=1.2)), 2)

    def test_erase_rebuilds_the_background(self):
        image = np.full((60, 200, 3), (40, 30, 20), np.uint8)
        image[24:34, 40:150] = (240, 240, 240)
        block = image_translation.Block([("Hola", (38, 22, 114, 14))])
        clean = image_translation.erase(image, [block])
        self.assertTrue((clean == (40, 30, 20)).all())
        background, foreground, flat = block.colors[0]
        self.assertEqual((background, foreground, flat),
                         ((40, 30, 20), (240, 240, 240), True))

    def test_mismatched_line_count_translates_one_by_one(self):
        blocks = [image_translation.Block([(t, (0, 0, 9, 9))])
                  for t in ("one", "two", "www.example.com", "2026")]
        with mock.patch.object(translator, "translate",
                               lambda text, *_: "x " + text.replace("\n", " ")):
            changed = image_translation.translate_blocks(blocks, "es")
        self.assertEqual([b.translation for b in changed], ["x one", "x two"])


class TestLiterals(unittest.TestCase):
    def test_emails_and_links_survive_translation(self):
        kept = image_translation.keep_literals(
            "Write to help@example.com or https://a.io/x",
            "Escribe a ayuda@example.com o https://a.io/equis")
        self.assertEqual(kept, "Escribe a help@example.com o https://a.io/x")
        self.assertFalse(image_translation.translatable("help@example.com"))


class TestDamagedLiterals(unittest.TestCase):
    def translated(self, text, reply):
        blocks = [image_translation.Block([(text, (0, 0, 9, 9))])]
        with mock.patch.object(translator, "translate", reply):
            image_translation.translate_blocks(blocks, "es")
        return blocks[0].translation

    def test_email_that_loses_its_at_sign_is_restored(self):
        self.assertEqual(
            self.translated("Contact: maria.prueba@example.com now",
                            lambda *_: "Contacto: maria.pruebaexample.com ahora"),
            "Contacto: maria.prueba@example.com ahora")

    def test_unrecognisable_email_is_kept_out_of_the_translator(self):
        def reply(text, *_):
            return "correo perdido" if "@" in text else f"<{text}>"

        self.assertEqual(self.translated("write ana@a.com today", reply),
                         "<write> ana@a.com <today>")


class TestOfflineMixedLanguages(unittest.TestCase):
    def translate(self, texts, notices):
        blocks = [image_translation.Block([(t, (0, i * 20, 90, 18))])
                  for i, t in enumerate(texts)]
        with mock.patch.object(offline_translation, "installed", lambda *_: True), \
                mock.patch.object(offline_translation, "translate",
                                  lambda text, _: "ES " + text):
            image_translation.translate_blocks(blocks, "es", offline=True,
                                               notices=notices)
        return [block.translation for block in blocks]

    def test_other_alphabets_are_left_and_reported(self):
        notices = []
        translated = self.translate(["Open the settings", "Прошивка модуля"], notices)
        self.assertEqual(translated, ["ES Open the settings", ""])
        self.assertEqual(len(notices), 1)
        self.assertIn("Sin traducir 1 párrafo", notices[0])

    def test_only_other_alphabets_is_still_an_error(self):
        with self.assertRaisesRegex(RuntimeError, "hace falta conexión"):
            self.translate(["Прошивка модуля"], [])


class TestCyrillic(unittest.TestCase):
    def review(self, main, slavic):
        """Lo que queda, y qué renglones tuvo que releer el eslavo."""
        asked = []

        def reader(answers):
            def read(args):
                if answers is slavic:
                    asked.append(list(args.img))
                found = [answers[name] for name in args.img]
                return SimpleNamespace(txts=[t for t, _ in found], scores=[s for _, s in found],
                                       word_results=[None] * len(found))
            return read

        with mock.patch.object(ocr_engine, "_slavic_reader", lambda: reader(slavic)):
            found = ocr_engine._TwoAlphabets(reader(main))(Request(list(main), False))
        return list(found.txts), asked

    def test_doubtful_and_blank_lines_come_from_the_slavic_reader(self):
        texts, asked = self.review(
            {"a": ("En diferentes", 0.99), "b": ("LU .", 0.84), "c": ("", 0.0),
             "d": ("PECTOPAH", 0.97), "e": ("設定", 0.99)},
            {"a": ("En diferentes", 0.97), "b": ("и совместимых модулей.", 0.94),
             "c": ("Прошивка", 0.99), "d": ("РЕСТОРАН", 0.98)})
        self.assertEqual(texts, ["En diferentes", "и совместимых модулей.", "Прошивка",
                                 "РЕСТОРАН", "設定"])
        self.assertEqual(asked, [["b", "c"], ["a", "d"]])

    def test_without_cyrillic_only_the_doubtful_line_is_read_twice(self):
        texts, asked = self.review(
            {"a": ("Guardar", 0.99), "b": ("Cance1ar", 0.7)}, {"b": ("Cancelar", 0.9)})
        self.assertEqual(texts, ["Guardar", "Cance1ar"])
        self.assertEqual(asked, [["b"]])

    def test_latin_letters_drawn_as_cyrillic_are_repaired(self):
        self.assertEqual(ocr_engine._latin_twins("FLUХ и Прошивка ESР32"), "FLUX и Прошивка ESP32")


class TestLineReader(unittest.TestCase):
    def test_lines_come_back_in_order_and_cancelling_leaves_it_usable(self):
        engine = ocr_engine._engine()
        if ocr_engine.backend != "openvino":
            self.skipTest("sin OpenVINO")
        reader = getattr(engine.text_rec, "reader", engine.text_rec)
        images = []
        for text in ("Save", "The garden looks nice today", "Open file"):
            image = np.full((40, 22 * len(text) + 16, 3), 255, np.uint8)
            cv2.putText(image, text, (8, 29), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
            images.append(image)
        stop = threading.Event()
        stop.set()
        stopping.listen(stop)
        try:
            with self.assertRaises(stopping.Stopped):
                reader(Request(images, False))
        finally:
            stopping.listen(None)
        self.assertEqual(list(reader(Request(images, False)).txts),
                         ["Save", "The garden looks nice today", "Open file"])

    def test_the_light_model_belongs_to_the_one_rapidocr_brings(self):
        if ocr_engine._engine() and ocr_engine.backend != "openvino":
            self.skipTest("sin OpenVINO")
        import openvino
        core, settings = openvino.Core(), ocr_engine._engine().cfg.Rec
        # Si falla, RapidOCR cambió el modelo: repetir tools/ocr_cuantizar.py.
        self.assertIn("quicksnap_origin", line_reader._load(core, settings).get_rt_info())
        url = line_reader._source(settings)[0]
        with mock.patch.object(line_reader, "_source", return_value=(url, "otro")), \
                mock.patch.object(line_reader, "_original", return_value="modelo.onnx"), \
                mock.patch.object(openvino.Core, "read_model", autospec=True,
                                  side_effect=openvino.Core.read_model) as read:
            with self.assertRaises(Exception):      # noqa: B017 - el original aquí no existe
                line_reader._load(core, settings)
            self.assertEqual(read.call_args.args[1], "modelo.onnx")


class TestPrivacy(unittest.TestCase):
    def test_detects_personal_data_and_ignores_ordinary_text(self):
        for text in ("escribe a ana@ejemplo.com", "Tel. +34 612 345 678",
                     "4111 1111 1111 1111", "ES91 2100 0418 4502 0005 1332",
                     "password: hunter2", "IP 192.168.1.10", "DNI 12345678Z"):
            self.assertTrue(privacy.is_sensitive(text), text)
        for text in ("Total: 1.249,90 €", "26/12/2026 09:41:24",
                     "versión 2.3.0", "Eliminar 24 archivos", "1920 x 1080"):
            self.assertFalse(privacy.is_sensitive(text), text)


class SmartCase(OverlayCase):
    def wait(self):
        deadline = time.time() + 5
        while getattr(self.tools.canvas, "busy", False) and time.time() < deadline:
            app.processEvents()
            time.sleep(0.01)

    def press(self, key, shift=False):
        modifiers = Qt.KeyboardModifier.ControlModifier
        if shift:
            modifiers |= Qt.KeyboardModifier.ShiftModifier
        self.key(key, modifiers)
        self.wait()


class TestTranslateOnImage(SmartCase):
    def test_paints_over_toggles_back_and_is_captured(self):
        with mock.patch.object(ocr_engine, "recognize",
                               lambda *a, **k: found(LINE)), \
                mock.patch.object(translator, "translate",
                                  lambda *a: "Actualiza tu método de pago"):
            self.press(Qt.Key.Key_T, shift=True)
            translated = self.tools.canvas.base.copy()
            self.assertFalse((translated == 255).all())
            self.assertEqual(self.tools.action_buttons["translate"].text(),
                             "Original")
            self.press(Qt.Key.Key_T, shift=True)
            self.assertTrue((self.tools.canvas.base == 255).all())
            self.press(Qt.Key.Key_T, shift=True)
        self.press(Qt.Key.Key_C)
        self.assertTrue(np.array_equal(self.result[0], translated))
        self.assertTrue(self.session.modified)


class TestCensorSensitive(SmartCase):
    def test_adds_undoable_blocks_over_sensitive_lines_only(self):
        lines = found(LINE, ("ana@ejemplo.com", (20, 80, 130, 18)))
        with mock.patch.object(ocr_engine, "recognize", lambda *a, **k: lines):
            self.press(Qt.Key.Key_H)
        items = self.tools.canvas.items_list
        self.assertEqual([i.kind for i in items], ["redact"])
        self.assertTrue(items[0].rect().contains(80, 89))
        self.press(Qt.Key.Key_Z)
        self.assertEqual(self.tools.canvas.items_list, [])


if __name__ == "__main__":
    unittest.main()
