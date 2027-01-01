"""Los arreglos alrededor del modelo, con un modelo de mentira."""
import threading
import types
import unittest
from collections import OrderedDict
from unittest import mock

from core import offline_translation as offline
from core import stopping


class Fixes(unittest.TestCase):
    def translate(self, text, answers):
        seen = []

        class Model:
            def translate_batch(self, batch, **_options):
                seen.extend(" ".join(tokens[:-1]) for tokens in batch)
                found = [types.SimpleNamespace(hypotheses=[answers.pop(0).split()])
                         for _ in batch]
                return [types.SimpleNamespace(result=lambda each=each: each) for each in found]

        coder = types.SimpleNamespace(encode=lambda s, out_type: s.split(),
                                      decode=" ".join)
        with mock.patch.object(offline, "_load", return_value=(Model(), coder, coder)), \
                mock.patch.object(offline, "_memory", OrderedDict()):
            return offline.translate(text, "es"), seen

    def test_bullets_survive_and_known_labels_skip_the_model(self):
        result, seen = self.translate("• Unlimited storage\nLEARN MORE\n2) Out of stock",
                                      ["Almacenamiento ilimitado"])
        self.assertEqual(result, "• Almacenamiento ilimitado\nMÁS INFORMACIÓN\n2) Agotado")
        self.assertEqual(seen, ["Unlimited storage"])

    def test_unknown_capital_is_not_filled_with_the_source_word(self):
        result, seen = self.translate("Index of files", ["<unk> ndice"])
        self.assertEqual(result, "Índice")
        self.assertEqual(len(seen), 1)

    def test_other_unknowns_are_still_copied_from_the_source(self):
        result, seen = self.translate("Meet Zoë", ["Conoce a <unk>", "Conoce a Zoë"])
        self.assertEqual(result, "Conoce a Zoë")
        self.assertEqual(len(seen), 2)

    def test_lost_capitals_and_terms_are_restored(self):
        result, _ = self.translate(
            "Last updated today\nThe index of files\nSee the pull request",
            # Las más largas van primero al modelo.
            ["ndice de archivos", "Ver la solicitud de retiro",
             "ltima actualización. ptimo, el nico"])
        self.assertEqual(result, "Última actualización. Óptimo, el nico\n"
                                 "Índice de archivos\nVer la pull request")

    def test_repeated_sentences_are_translated_once(self):
        result, seen = self.translate("Reply\nSave\nReply\nReply", ["Responder", "Guardar"])
        self.assertEqual(result, "Responder\nGuardar\nResponder\nResponder")
        self.assertEqual(seen, ["Reply", "Save"])

    def test_cancelling_stops_handing_out_sentences(self):
        stop = threading.Event()
        stopping.listen(stop)
        self.addCleanup(stopping.listen, None)
        handed = []

        class Model:
            def translate_batch(self, batch, **_options):
                handed.append(len(batch))
                stop.set()
                return [types.SimpleNamespace(result=lambda: self.fail("no hay que esperar"))
                        for _ in batch]

        with self.assertRaises(stopping.Stopped):
            offline._decode(Model(), [["a"]] * 100, False)
        self.assertEqual(handed, [8])


if __name__ == "__main__":
    unittest.main()
