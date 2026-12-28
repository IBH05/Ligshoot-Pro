import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

import numpy as np

from core import azure


class AzureTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.usage = Path(folder.name) / "uso.json"
        self.config = {"key": "k", "region": "westeurope", "usage": str(self.usage),
                       "limit": 10,
                       "endpoint": "https://x.cognitiveservices.azure.com/"}

    def test_never_passes_the_monthly_limit(self):
        azure.reserve(self.usage, "chars", 8, 10, date(2026, 1, 2))
        with self.assertRaises(azure.AzureError):
            azure.reserve(self.usage, "chars", 3, 10, date(2026, 1, 30))
        azure.reserve(self.usage, "chars", 2, 10, date(2026, 1, 30))
        azure.reserve(self.usage, "chars", 9, 10, date(2026, 2, 1))   # mes nuevo
        self.assertEqual(json.loads(self.usage.read_text()),
                         {"2026-02-01": {"chars": 9}})

    def test_an_unreadable_counter_sends_nothing(self):
        self.usage.write_text("{roto")
        with mock.patch.object(azure, "_post") as post:
            with self.assertRaises(azure.AzureError):
                azure.translate(["Hi"], "es", self.config)
            post.assert_not_called()

    def test_translate_sends_key_and_counts_before(self):
        answer = [{"translations": [{"text": "Hola", "to": "es"}]}]
        with mock.patch.object(azure, "_post", return_value=answer) as post:
            self.assertEqual(azure.translate(["Hello"], "es", self.config), ["Hola"])
            url, headers, body = post.call_args.args
            self.assertIn("to=es", url)
            self.assertEqual(headers["Ocp-Apim-Subscription-Region"], "westeurope")
            self.assertEqual(json.loads(body), [{"Text": "Hello"}])
        with mock.patch.object(azure, "_post") as post:
            with self.assertRaises(azure.AzureError):
                azure.translate(["Hello!"], "es", self.config)     # 5 + 6 > 10
            post.assert_not_called()

    def test_key_only_goes_to_azure(self):
        image = np.zeros((20, 20, 3), np.uint8)
        for endpoint in ("http://x.cognitiveservices.azure.com",
                         "https://evil.example/x.cognitiveservices.azure.com",
                         "https://x.cognitiveservices.azure.com.evil.example"):
            with mock.patch.object(azure, "_post") as post:
                with self.assertRaises(azure.AzureError):
                    azure.read(image, {**self.config, "endpoint": endpoint})
                post.assert_not_called()

    def test_read_answer_keeps_lines_and_words(self):
        polygon = [{"x": 1, "y": 2}, {"x": 41, "y": 2}, {"x": 41, "y": 12}, {"x": 1}]
        answer = {"readResult": {"blocks": [{"lines": [{
            "text": "Hello there", "boundingPolygon": polygon,
            "words": [{"text": "Hello", "boundingPolygon": polygon}]}]}]}}
        with mock.patch.object(azure, "_post", return_value=answer) as post:
            found = azure.read(np.zeros((20, 20, 3), np.uint8), self.config)
            self.assertTrue(post.call_args.args[2].startswith(b"\x89PNG"))
        self.assertEqual(found["text"], "Hello there")
        self.assertEqual(found["words"][0][0], "Hello")
        self.assertEqual(found["segments"][0][1][:2], (1.0, 0.0))


if __name__ == "__main__":
    unittest.main()
