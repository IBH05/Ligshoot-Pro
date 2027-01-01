"""El vocabulario de informática: solo actúa donde de verdad es jerga."""

import unittest

from core import vocabulary


class VocabularyTest(unittest.TestCase):
    def test_jargon_is_said_in_plain_words(self):
        for text, plain in (
                ("Push your changes before the next build.",
                 "Upload your changes before the next compilation."),
                ("Who pushed to main?", "Who uploaded to main?"),
                ("Merge conflict: resolve it and commit again.",
                 "Conflict in the merge: resolve it and make a commit again."),
                ("Roll back the last release.", "Undo the last version."),
                ("Roll back to version 2.", "Go back to version 2."),
                ("Out of memory", "Insufficient memory"),
                ("Checkout the develop branch.", "Switch to the develop branch.")):
            self.assertEqual(vocabulary.simplify(text, "es"), plain)

    def test_everyday_sentences_are_left_alone(self):
        for text in ("He pushed the main door and went in.", "Push to main street.",
                     "They want to build a new hospital.", "The build quality is great.",
                     "She was afraid to commit to the relationship.", "Commit your time to others.",
                     "The company will release its results on Monday.", "Release date: May 3",
                     "Her latest release topped the charts.", "The car crashed at the corner.",
                     "The system ran out of memory.", "The film script was written in 1990.", "The thread of the needle broke."):
            self.assertEqual(vocabulary.simplify(text, "es"), text)
            self.assertEqual(vocabulary.hints(text, "es"), [], text)

    def test_known_slips_are_repaired_only_with_their_cause(self):
        self.assertEqual(vocabulary.repair("Revert this commit", "Revertir este compromiso", "es"),
                         "Revertir este commit")
        self.assertEqual(vocabulary.repair("The script runs at night", "El guión funciona de noche", "es"),
                         "El script funciona de noche")
        self.assertEqual(vocabulary.repair("The actor read the script", "El actor leyó el guión", "es"),
                         "El actor leyó el guión")
        self.assertEqual(vocabulary.repair("Close the pull request", "Cierra la solicitud de retirada", "es"),
                         "Cierra la pull request")

    def test_other_languages_have_no_rules(self):
        self.assertEqual(vocabulary.simplify("Push your changes", "fr"), "Push your changes")
        self.assertEqual(vocabulary.hints("Push your changes", "fr"), [])


if __name__ == "__main__":
    unittest.main()
