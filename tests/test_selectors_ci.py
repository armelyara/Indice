"""Regression tests for the Ivorian phone selector and the French date selectors
added to indice_core.GENERIC_SELECTORS.

Run from the repo root, no third-party deps:
    python3 -m unittest discover -s tests
"""
import unittest

from indice.indice_core import CorrelationEngine


def _spans(text):
    """Return the chosen (non-overlapping) selector spans for a text, with NER off."""
    engine = CorrelationEngine({"patterns": [], "lexicon": []}, use_ner=False)
    return engine._extract(text)


def _by_label(text, label):
    return [s["display"] for s in _spans(text) if s["label"] == label]


class IvorianPhoneSelector(unittest.TestCase):
    def test_plus225_spaced(self):
        self.assertIn("+225 07 08 09 10 11", _by_label("Appelle +225 07 08 09 10 11 vite.", "PHONE"))

    def test_dotted(self):
        self.assertIn("07.08.09.10.11", _by_label("Numero 07.08.09.10.11 confirme.", "PHONE"))

    def test_00225_prefix(self):
        self.assertIn("00225 01 02 03 04 05", _by_label("Joindre 00225 01 02 03 04 05 svp.", "PHONE"))

    def test_compact(self):
        self.assertIn("0102030405", _by_label("Son portable 0102030405 est actif.", "PHONE"))

    def test_no_phone_in_spaced_date_tail(self):
        # "12 03 2025 10" is a date fragment, not a 10-digit Ivorian number
        self.assertEqual(_by_label("Reunion le 12 03 2025 10 heures.", "PHONE"), [])

    def test_no_phone_in_amount(self):
        self.assertEqual(_by_label("Un marche de 1 000 000 FCFA environ.", "PHONE"), [])


class FrenchDateSelectors(unittest.TestCase):
    def test_day_month_year_kept_whole(self):
        self.assertEqual(_by_label("Signe le 12 mars 2025 au palais.", "DATE"), ["12 mars 2025"])

    def test_premier_day_kept_whole(self):
        self.assertEqual(_by_label("Promulgue le 1er ao\u00fbt 2024 enfin.", "DATE"), ["1er ao\u00fbt 2024"])

    def test_numeric_dmy_kept_whole(self):
        self.assertEqual(_by_label("Date du 12/03/2025 sur l'acte.", "DATE"), ["12/03/2025"])

    def test_month_year_unchanged(self):
        self.assertEqual(_by_label("Vers mars 2025 selon la source.", "DATE"), ["mars 2025"])

    def test_bare_year_unchanged(self):
        self.assertEqual(_by_label("Deja en 2019 le dossier existait.", "DATE"), ["2019"])


if __name__ == "__main__":
    unittest.main()
