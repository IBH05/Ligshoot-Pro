"""La traducción rápida: idiomas, arreglos y motor, sin descargar ningún modelo."""
import gzip
import hashlib
import io
import os
import struct
import tempfile
import threading
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest import mock

import numpy as np

from core import image_translation, language, marian, stopping
from core import offline_translation as offline


class Languages(unittest.TestCase):
    def test_sentences_are_recognised(self):
        for text, code in (
                ("Vous n'avez pas les droits nécessaires pour ouvrir ce dossier.", "fr"),
                ("Não foi possível concluir a instalação do seu programa.", "pt"),
                ("Bitte starten Sie den Computer neu.", "de"), ("Save changes", "en"),
                ("¿Seguro que deseas eliminar 24 archivos?", "es"), ("Повторите попытку", "ru"),
                ("Спробуйте ще раз їх відкрити", "uk"), ("変更を保存しますか", "ja"), ("请先充值", "zh"),
                ("열기", ""), ("12:45", "")):
            self.assertEqual(language.guess([text]), [code], text)

    def test_short_texts_follow_the_rest_of_the_screen(self):
        french = ["Enregistrer les modifications", "Ouvrir le fichier", "Paramètres du compte"]
        self.assertEqual(language.guess(["Menu", "Document"]), ["en", "en"])
        self.assertEqual(language.guess([*french, "Menu", "Document"]), ["fr"] * 5)
        self.assertEqual(language.guess([*french, "The file could not be opened"])[-1], "en")

    def test_a_lone_title_in_ideograms_is_japanese_among_japanese(self):
        self.assertEqual(language.guess(["設定", "ファイルを開く"]), ["ja", "ja"])

    def test_nothing_is_claimed_without_being_sure(self):
        self.assertEqual(language.guess(["OK"], ()), [""])


class Pretend:
    """Un modelo de mentira: responde de una lista y apunta lo que le piden."""

    def __init__(self, answers):
        self.answers, self.seen = answers, []

    def translate(self, sentences):
        self.seen += sentences
        return [self.answers.get(s, f"Es {s}") for s in sentences]


class Translating(unittest.TestCase):
    def setUp(self):
        self.models, self.have = {}, {"es", "fr"}
        for name, value in (("_load", lambda pair: self.models.setdefault(pair, Pretend({}))),
                            ("_memory", OrderedDict()), ("downloaded", lambda code: code in self.have)):
            patch = mock.patch.object(offline, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def model(self, pair, answers):
        self.models[pair] = Pretend(answers)
        return self.models[pair].seen

    def test_bullets_survive_and_known_labels_skip_the_model(self):
        seen = self.model("en-es", {"Unlimited storage": "Almacenamiento ilimitado"})
        self.assertEqual(offline.translate("• Unlimited storage\nLEARN MORE\n2) Out of stock", "es", "en"),
                         "• Almacenamiento ilimitado\nMÁS INFORMACIÓN\n2) Agotado")
        self.assertEqual(seen, ["Unlimited storage"])

    def test_quirks_of_the_model_are_cleaned(self):
        self.model("en-es", {"John Smith": "¿John Smith", "File formats": "Categoría:Formatos",
                             "locked by": "Bloqueado por", "Ready?": "¿Listo?"})
        self.assertEqual(offline.translate("John Smith\nFile formats\nlocked by\nReady?", "es", "en"),
                         "John Smith\nFormatos\nbloqueado por\n¿Listo?")

    def test_terms_are_said_plainly_and_repaired(self):
        seen = self.model("en-es", {"See the pull request": "Ver la solicitud de extracción"})
        self.assertEqual(offline.translate("See the pull request", "es", "en"), "Ver la pull request")
        offline.translate("Push your changes", "es", "en")
        self.assertEqual(seen[-1], "Upload your changes")

    def test_repeated_sentences_are_translated_once(self):
        seen = self.model("en-es", {})
        offline.translate("One thing. Other thing.\nOne thing.", "es", "en")
        offline.translate("Other thing.", "es", "en")
        self.assertEqual(seen, ["One thing.", "Other thing."])

    def test_two_languages_go_through_english(self):
        self.model("fr-en", {"Ouvrir le fichier maintenant": "Open the file now"})
        seen = self.model("en-es", {"Open the file now": "Abrir el archivo ahora"})
        self.assertEqual(offline.translate("Ouvrir le fichier maintenant", "es"), "Abrir el archivo ahora")
        self.assertEqual(seen, ["Open the file now"])

    def test_what_is_already_translated_or_is_no_text_stays(self):
        text = "Configuración de la cuenta\nGuardar cambios\nC:\\Users\\demo\n12:45"
        self.assertEqual(offline.translate(text, "es"), text)
        self.assertEqual(self.models, {})

    def test_a_lone_button_is_recognised_by_its_name(self):
        self.assertEqual(offline.languages_of(["Compartir"], "en"), ["es"])
        self.assertEqual(offline.languages_of(["Done"], "es"), ["en"])

    def test_says_what_has_to_be_downloaded(self):
        german = "Bitte starten Sie den Computer neu, um das Update abzuschließen."
        with self.assertRaisesRegex(RuntimeError, "falta descargar: alemán"):
            offline.translate(german, "es")
        with self.assertRaisesRegex(RuntimeError, "falta descargar: italiano"):
            offline.translate("Open the file", "it")
        for text, target in (("Open the file", "ko"), ("파일을 열 수 없습니다", "es")):
            with self.assertRaisesRegex(RuntimeError, "solo se traduce con internet"):
                offline.translate(text, target)
        self.assertFalse(offline.knows([german], "es"))
        self.assertTrue(offline.knows(["Open the file", "Ouvrir le fichier", "Ya está"], "es"))

    def test_the_rest_of_the_screen_is_still_translated(self):
        texts = ["Open the settings of this app", "Bitte starten Sie den Computer neu."]
        blocks = [image_translation.Block([(t, (0, i * 20, 90, 18))]) for i, t in enumerate(texts)]
        notices = []
        image_translation.translate_blocks(blocks, "es", offline=True, notices=notices)
        self.assertEqual([b.translation for b in blocks], ["Es Open the settings of this app", ""])
        self.assertEqual(notices, ["Sin traducir 1 párrafo: Para traducir sin internet falta descargar: alemán."])

    def test_sentences_are_split_where_they_end(self):
        for text, parts in (
                ("It is done. Try again!", ["It is done.", "Try again!"]),
                ("Ask Mr. Smith about version 2. 5 files left", ["Ask Mr. Smith about version 2. 5 files left"]),
                ("Готово. Попробуйте ещё раз.", ["Готово.", "Попробуйте ещё раз."]),
                ("保存しました。次へ", ["保存しました。", "次へ"]),
                ('He said "no." Then left.', ['He said "no."', "Then left."])):
            self.assertEqual(offline._split(text), parts)

    def test_every_language_has_a_name_and_english_on_the_other_side(self):
        for code in offline.packs():
            self.assertIn(code, language.NAMES)
            self.assertIn(f"{code}-en", offline._catalog()["pairs"])
        self.assertEqual(offline.packs()[0], "es")


class Downloading(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.models = Path(folder.name) / "models"
        content = b"contenido" * 100
        self.packed = gzip.compress(content)
        file = {"path": "x.gz", "size": len(self.packed), "sha256": hashlib.sha256(content).hexdigest()}
        catalog = {"url": "https://ejemplo", "pairs": {p: {"model": file, "vocab": file} for p in ("fr-en", "en-fr")}}
        for patch in (mock.patch.dict(os.environ, {"QUICKSNAP_DATA_DIR": folder.name}),
                      mock.patch.object(offline, "_catalog", lambda: catalog)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_both_directions_arrive_and_the_old_models_go(self):
        old, other = self.models / "opus_en_es", self.models / "avanzada"
        for each in (old, other):
            each.mkdir(parents=True)
        told = []
        with mock.patch("urllib.request.urlopen", lambda *a, **k: io.BytesIO(self.packed)):
            offline.download("fr", told.append)
        self.assertTrue(offline.downloaded("fr") and offline.installed("fr") and offline.installed("en"))
        self.assertEqual((told[-1], old.exists(), other.exists()), (99, False, True))

    def test_a_cut_or_strange_file_is_not_installed(self):
        for data in (self.packed[:-30], b"otra cosa", gzip.compress(b"otra cosa")):
            with mock.patch("urllib.request.urlopen", lambda *a, data=data, **k: io.BytesIO(data)), \
                    self.assertRaisesRegex(RuntimeError, "no es el esperado"):
                offline.download("fr")
            self.assertFalse(offline.downloaded("fr"))
            self.assertEqual(list((self.models / "rapida").iterdir()), [])


SIZE, HEADS = 16, 2


def tiny_model(rng, words):
    """Un modelo Marian de juguete, con pesos al azar y el formato de verdad."""
    found = {"special:model.yml": (0x101, (1,), b"".join(
        f"{key}: {value}\n".encode() for key, value in (
            ("type", "transformer"), ("transformer-decoder-autoreg", "rnn"), ("dec-cell", "ssru"),
            ("transformer-postprocess", "dan"), ("transformer-ffn-activation", "relu"),
            ("tied-embeddings-all", "true"), ("dim-emb", SIZE), ("transformer-heads", HEADS),
            ("enc-depth", 1), ("dec-depth", 1))) + b"\0")}

    def numbers(name, *shape):
        found[name] = 0x404, shape, rng.normal(0, 0.5, shape).astype("<f4").tobytes()

    def table(name, rows, columns, measured=True):
        # Traspuestas, con la escala detrás.
        found[name] = (0x4101, (rows, columns),
                       rng.integers(-127, 128, rows * columns, np.int8).tobytes() + struct.pack("<f", 90.0))
        if measured:
            found[name + "_QuantMultA"] = 0x404, (1, 1), struct.pack("<f", 20.0)

    table("Wemb", words, SIZE, False)
    found["none_QuantMultA"] = 0x404, (1, 1), struct.pack("<f", 20.0)
    numbers("decoder_ff_logit_out_b", 1, words)
    for name in ("encoder_l1_self", "decoder_l1_context"):
        for part in "qkvo":
            table(f"{name}_W{part}", SIZE, SIZE)
            numbers(f"{name}_b{part}", 1, SIZE)
        for part in ("scale", "bias"):
            numbers(f"{name}_Wo_ln_{part}", 1, SIZE)
    for name in ("encoder_l1_ffn", "decoder_l1_ffn"):
        for part, shape in (("1", (SIZE, 32)), ("2", (32, SIZE))):
            table(f"{name}_W{part}", *shape)
            numbers(f"{name}_b{part}", 1, shape[1])
        for part in ("scale", "bias"):
            numbers(f"{name}_ffn_ln_{part}", 1, SIZE)
    for part in ("scale", "bias"):
        numbers(f"decoder_l1_rnn_ffn_ln_{part}", 1, SIZE)
    table("decoder_l1_rnn_W", SIZE, SIZE)
    table("decoder_l1_rnn_Wf", SIZE, SIZE)
    numbers("decoder_l1_rnn_bf", 1, SIZE)
    return found


def pack(weights):
    data = struct.pack("<QQ", 1, len(weights))
    for name, (kind, shape, content) in weights.items():
        data += struct.pack("<QQQQ", len(name) + 1, kind, len(shape), len(content))
    data += b"".join(name.encode() + b"\0" for name in weights)
    data += b"".join(struct.pack(f"<{len(shape)}i", *shape) for _, shape, _ in weights.values())
    filling = -(len(data) + 8) % 256
    return data + struct.pack("<Q", filling) + bytes(filling) + b"".join(c for *_, c in weights.values())


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import openvino  # noqa: F401
            import sentencepiece
        except ImportError as exc:
            raise unittest.SkipTest(str(exc)) from exc
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        with (cls.folder / "vocab").open("wb") as out:
            sentencepiece.SentencePieceTrainer.train(
                sentence_iterator=iter(["open the file now", "close the big window", "save and quit"] * 9),
                model_writer=out, vocab_size=60, hard_vocab_limit=False, minloglevel=2,
                unk_id=1, eos_id=0, bos_id=-1)
        words = sentencepiece.SentencePieceProcessor(model_file=str(cls.folder / "vocab")).get_piece_size()
        cls.weights = tiny_model(np.random.default_rng(3), words)
        (cls.folder / "model").write_bytes(pack(cls.weights))
        cls.engine = marian.Translator(cls.folder / "model", cls.folder / "vocab")

    def test_the_file_is_read_whole(self):
        read = marian.read_weights(memoryview(pack(self.weights)))
        self.assertEqual({name: (kind, tuple(shape), bytes(content)) for name, (kind, shape, content) in read.items()},
                         self.weights)

    def test_the_company_does_not_change_a_translation(self):
        texts = ["open the file", "save", "close the big window and save the file now", "", "quit now"]
        alone = [self.engine.translate([text])[0] for text in texts]
        self.assertTrue(any(alone))
        self.assertEqual(self.engine.translate(texts), alone)
        self.assertEqual(self.engine.translate(texts, batch=2), alone)

    def test_other_networks_are_refused(self):
        strange = {**self.weights, "special:model.yml": (0x101, (1,), b"type: transformer\ndec-cell: gru\n\0")}
        with self.assertRaisesRegex(ValueError, "dec-cell"):
            marian._Network(strange)

    def test_it_can_be_cancelled(self):
        stop = threading.Event()
        stop.set()
        stopping.listen(stop)
        self.addCleanup(stopping.listen, None)
        with self.assertRaises(stopping.Stopped):
            self.engine.translate(["open the file"])


if __name__ == "__main__":
    unittest.main()
