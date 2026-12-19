"""Regression tests for passage dates in dossier_analyze.analyze().

When a source carries no published_date, the passage date is read from the text
itself (via Moira) and flagged date_from_text; when the source has a published_date,
that date wins and the flag is False.

Run from the repo root, no third-party deps:
    python3 -m unittest discover -s tests
"""
import unittest

from indice.dossier_analyze import analyze


def _dossier(published_date):
    src = {
        "id": "s1",
        "title": "Note",
        "raw_text": "Le 12 mars 2025 Kouassi a signe le contrat.",
    }
    if published_date is not None:
        src["published_date"] = published_date
    return {"name": "Kouassi", "sources": [src]}


class PassageDates(unittest.TestCase):
    def test_undated_source_reads_date_from_text(self):
        result = analyze(_dossier(published_date=None))
        passages = result["passages"]
        self.assertTrue(passages)
        self.assertEqual(passages[0]["date"], "2025-03-12")
        self.assertTrue(passages[0]["date_from_text"])

    def test_source_date_wins_over_text(self):
        result = analyze(_dossier(published_date="2020-01-01"))
        passages = result["passages"]
        self.assertTrue(passages)
        self.assertEqual(passages[0]["date"], "2020-01-01")
        self.assertFalse(passages[0]["date_from_text"])


if __name__ == "__main__":
    unittest.main()
