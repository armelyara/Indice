"""Regression tests for the PDF export in dossier_export.to_pdf().

Locks the fpdf2 full-width-cursor fix: a dossier with many sources, accents,
currency symbols, guillemets and a long unbreakable URL must render to a valid,
multi-page PDF without the "Not enough horizontal space" crash.

Run from the repo root:
    python3 -m unittest discover -s tests
fpdf2 (and, for the text checks, PyMuPDF/fitz) are optional; tests skip if absent.
"""
import importlib.util
import unittest

from indice.dossier_analyze import analyze
from indice.dossier_export import to_pdf

_HAS_FPDF = importlib.util.find_spec("fpdf") is not None
_HAS_FITZ = importlib.util.find_spec("fitz") is not None

# A 160-char URL with no space -- the kind of token that cannot be wrapped and so
# used to overflow the full-width cell.
_LONG_URL = "https://exemple.ci/" + "a" * 141


def _dossier():
    sources = []
    for i in range(25):
        sources.append({
            "id": "s%02d" % i,
            "title": "Note n\u00b0%d \u2014 r\u00e9union \u00e0 Abidjan" % i,
            "platform": "presse",
            "orientation": "unknown",
            "published_date": "2025-%02d-12" % ((i % 12) + 1),
            "url": _LONG_URL,
            "raw_text": (
                "Le 12 mars 2025 Kouassi a re\u00e7u 1 000 000 \u20ac selon "
                "\u00ab la presse \u00bb lors de l'enqu\u00eate."
            ),
        })
    return {"name": "Kouassi \u2014 enqu\u00eate", "id": "D-001",
            "operator": "A. Yara", "sources": sources}


@unittest.skipUnless(_HAS_FPDF, "fpdf2 not installed")
class DossierExportPdf(unittest.TestCase):
    def test_valid_pdf_bytes(self):
        dossier = _dossier()
        pdf = to_pdf(dossier, analyze(dossier))
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))

    def test_empty_dossier(self):
        # No sources, empty analysis -- must not crash.
        pdf = to_pdf({"name": "Vide", "sources": []}, {})
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertTrue(pdf.rstrip().endswith(b"%%EOF"))

    @unittest.skipUnless(_HAS_FITZ, "PyMuPDF (fitz) not installed")
    def test_multipage_and_text(self):
        import fitz

        dossier = _dossier()
        pdf = to_pdf(dossier, analyze(dossier))
        doc = fitz.open(stream=pdf, filetype="pdf")
        self.assertGreater(doc.page_count, 1)
        text = "".join(page.get_text() for page in doc)
        for needle in ("DOSSIER - Kouassi", "Juxtaposition dans le temps",
                       "Entites extraites", "Sources versees",
                       "Developpe par The Day Info"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
