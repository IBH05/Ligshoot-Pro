"""El motor de texto de la interfaz web, con OCR y traductor de mentira."""

import io
import json
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "motor")]

import numpy as np  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

import motor  # noqa: E402

app = QApplication.instance() or QApplication([])

FOUND = {"segments": [("Hello world", (10, 10, 110, 20))],
         "words": [("Hello", (10, 10, 50, 20)), ("world", (70, 10, 50, 20))]}


def ask(requests):
    """Envía peticiones seguidas por el canal y devuelve [(respuesta, bytes)]."""
    sent = b"".join(json.dumps({**r, "bytes": len(p)}).encode() + b"\n" + p
                    for r, p in requests)
    out = io.BytesIO()
    motor.serve(io.BytesIO(sent), out)
    out.seek(0)
    answers = []
    while line := out.readline():
        response = json.loads(line)
        answers.append((response, out.read(response["bytes"])))
    return answers


def picture(width=200, height=60):
    return bytes([255, 255, 255, 255]) * (width * height)


class Channel:
    """Una entrada a la que se le escribe mientras el motor trabaja."""

    def __init__(self):
        read, write = os.pipe()
        self.source, self._write = os.fdopen(read, "rb"), os.fdopen(write, "wb")

    def send(self, request, payload=b""):
        self._write.write(json.dumps({**request, "bytes": len(payload)}).encode() + b"\n" + payload)
        self._write.flush()

    def close(self):
        self._write.close()


class CancelTest(unittest.TestCase):
    def serve(self, channel):
        out = io.BytesIO()
        motor.serve(channel.source, out)
        channel.source.close()
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_a_running_request_stops_and_the_next_one_works(self):
        channel = Channel()
        channel.send({"cmd": "larga", "id": "a"})

        def handle(request, *_):
            if request["cmd"] != "larga":
                return {"hecho": request["cmd"]}, b""
            channel.send({"cmd": "cancel", "id": "a"})
            channel.send({"cmd": "otra", "id": "b"})
            channel.close()
            for _ in range(500):
                motor.stopping.check()
                time.sleep(0.01)
            return {}, b""

        with mock.patch.object(motor, "handle", handle):
            first, second = self.serve(channel)
        self.assertEqual((first["ok"], first.get("stopped"), first["error"]), (False, True, "Cancelado"))
        self.assertEqual((second["ok"], second["hecho"]), (True, "otra"))

    def test_a_cancel_may_arrive_first_and_only_stops_its_own(self):
        channel = Channel()
        channel.send({"cmd": "cancel", "id": "b"})
        for name in ("a", "b", "c"):
            channel.send({"cmd": "ping", "id": name})
        channel.send({"cmd": "ping"})
        channel.close()
        self.assertEqual([a["ok"] for a in self.serve(channel)], [True, False, True, True])

    def test_other_threads_are_not_stopped(self):
        stop, failed = threading.Event(), []
        stop.set()
        motor.stopping.listen(stop)
        self.addCleanup(motor.stopping.listen, None)
        with self.assertRaises(motor.stopping.Stopped):
            motor.stopping.check()

        def tuning():
            try:
                motor.stopping.check()
            except motor.stopping.Stopped as exc:
                failed.append(exc)

        thread = threading.Thread(target=tuning)
        thread.start()
        thread.join()
        self.assertEqual(failed, [])


class PrivacyTest(unittest.TestCase):
    def test_openvino_telemetry_is_blocked(self):
        with self.assertRaises(ImportError):
            import openvino_telemetry  # noqa: F401


class ProcessorTest(unittest.TestCase):
    def test_amx_stays_off(self):
        # Con AMX a la vista, el lector a 8 bits cierra el programa en Windows.
        self.assertEqual(os.environ.get("ONEDNN_MAX_CPU_ISA"), "AVX512_CORE_FP16")


class MemoryTest(unittest.TestCase):
    def test_openvino_keeps_no_shape_cache(self):
        # Si RapidOCR cambia por dentro, esto avisa de que el ajuste se perdió.
        from rapidocr.inference_engine.openvino import main

        motor.ocr_engine._limit_openvino_memory()
        motor.ocr_engine._limit_openvino_memory()      # repetir no lo apila
        config = main.CPUConfig({}).get_config()
        self.assertEqual(config["CPU_RUNTIME_CACHE_CAPACITY"], "0")


class WarmTest(unittest.TestCase):
    def warm(self, installed=False, **request):
        with mock.patch.object(motor.ocr_engine, "warm_up") as reader, \
                mock.patch.object(motor.offline_translation, "installed", return_value=True), \
                mock.patch.object(motor.advanced_translation, "installed", return_value=installed), \
                mock.patch.object(motor.offline_translation, "warm") as translator:
            self.assertEqual(motor.handle({"cmd": "warm", "target": "es", **request}, b""), ({}, b""))
        return reader.called, translator.called

    def test_loads_only_what_will_be_used(self):
        azure = {"read": {"key": "x"}}
        self.assertEqual(self.warm(), (True, False))
        self.assertEqual(self.warm(offline=True, advanced="auto"), (True, True))
        # Con la avanzada, la rápida es lo primero que se enseña.
        self.assertEqual(self.warm(advanced="auto", installed=True), (True, True))
        self.assertEqual(self.warm(azure=azure), (False, False))
        self.assertEqual(self.warm(azure=azure, offline=True), (True, True))

    def test_reads_ahead_here_but_never_sends_it_out(self):
        request = {"cmd": "warm", "target": "es", "width": 4, "height": 3}
        with mock.patch.object(motor.ocr_engine, "recognize") as read, \
                mock.patch.object(motor.azure, "read") as sent:
            motor.handle(request, bytes(48))
            self.assertEqual(read.call_args.args[0].shape, (3, 4, 3))
            motor.handle({**request, "azure": {"read": {"key": "x"}}}, bytes(48))
        self.assertEqual((read.call_count, sent.call_count), (1, 0))


class MotorTest(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(motor.ocr_engine, "recognize", return_value=FOUND)
        self.ocr = patch.start()
        self.addCleanup(patch.stop)

    def test_translator_does_not_reserve_intel_memory(self):
        self.assertIsNotNone(motor.offline_translation)
        self.assertEqual(motor.os.environ.get("CT2_USE_MKL"), "0")

    def test_offline_never_uses_the_cloud(self):
        image = picture()
        head = {"cmd": "ocr", "width": 200, "height": 60, "offline": True,
                "azure": {"read": {"key": "k"}}}
        with mock.patch.object(motor.azure, "read") as read:
            motor.handle(head, image)
            read.assert_not_called()

    def test_cloud_reader_falls_back_to_this_computer(self):
        head = {"cmd": "ocr", "width": 200, "height": 60,
                "azure": {"read": {"key": "k"}}}
        with mock.patch.object(motor.azure, "read",
                               side_effect=motor.azure.AzureError("sin cuota")):
            response, _ = motor.handle(head, picture())
        self.assertTrue(response["lines"])
        self.assertIn("sin cuota", response["notice"])
        self.ocr.assert_called_once()

    def test_censor_never_leaves_the_computer(self):
        head = {"cmd": "censor", "width": 200, "height": 60,
                "azure": {"read": {"key": "k"}}}
        with mock.patch.object(motor.azure, "read") as read:
            motor.handle(head, picture())
            read.assert_not_called()

    def test_colour_order_is_converted(self):
        image, = motor._images(bytes([1, 2, 3, 255]), 1, 1, 1)
        self.assertEqual(image[0, 0].tolist(), [3, 2, 1])
        self.assertEqual(motor._rgba(image), bytes([1, 2, 3, 255]))

    def test_ocr_returns_selectable_lines(self):
        (response, data), = ask([({"cmd": "ocr", "width": 200, "height": 60}, picture())])
        self.assertTrue(response["ok"], response)
        line, = response["lines"]
        self.assertEqual(line["text"], "Hello world")
        self.assertEqual(len(line["xs"]), len(line["text"]) + 1)
        self.assertEqual(data, b"")

    def test_translate_reads_only_the_censored_image(self):
        visible = bytes([0, 0, 0, 255]) * (200 * 60)
        with mock.patch.object(motor.image_translation.translator, "translate",
                               return_value="Hola mundo"):
            (response, data), = ask([(
                {"cmd": "translate", "width": 200, "height": 60, "target": "es"},
                picture() + visible)])
        self.assertTrue(response["ok"], response)
        self.assertEqual(len(data), 200 * 60 * 4)
        self.assertEqual(response["lines"][0]["text"], "Hola mundo")
        self.assertEqual(response["blocks"], [{"x": 10, "y": 10, "width": 110,
                                               "height": 20, "original": "Hello world"}])
        self.assertEqual(int(np.max(self.ocr.call_args.args[0])), 0)

    def test_censor_returns_each_sensitive_box_once(self):
        self.ocr.return_value = {"segments": [("ana@ejemplo.com", (5, 5, 90, 12)),
                                              ("hola", (5, 30, 30, 12))], "words": []}
        (response, _), = ask([({"cmd": "censor", "width": 200, "height": 60,
                                "images": 2}, picture() * 2)])
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["boxes"], [[5, 5, 90, 12]])
        self.assertEqual(self.ocr.call_count, 2)

    def test_download_reports_progress_and_failure(self):
        release = threading.Event()

        def fake(target, progress):
            progress(40)
            release.wait(5)
            raise RuntimeError("sin conexión")

        with mock.patch.object(motor.offline_translation, "download", fake):
            (first, _), = ask([({"cmd": "download", "target": "es"}, b"")])
            self.assertEqual(first["target"], "es")
            release.set()
            for _ in range(200):
                (state, _), = ask([({"cmd": "status"}, b"")])
                if state["target"] is None:
                    break
                time.sleep(0.01)
        self.assertEqual(state["error"], "sin conexión")
        self.assertEqual(set(state["installed"]), {"es", "en"})

    def test_only_known_models_are_downloaded(self):
        (response, _), = ask([({"cmd": "download", "target": "fr"}, b"")])
        self.assertFalse(response["ok"])

    def test_an_error_does_not_stop_the_service(self):
        answers = ask([({"cmd": "ocr", "width": 9, "height": 9}, b"abc"),
                       ({"cmd": "nada", "width": 1, "height": 1}, b""),
                       ({"cmd": "ping"}, b"")])
        self.assertEqual([a["ok"] for a, _ in answers], [False, False, True])


if __name__ == "__main__":
    unittest.main()
