"""Regression tests for the injectable open extractor (NER) in indice_core.

Locks the three resolution paths and the loud degraded behaviour chosen for Indice:
warn and continue (never fail) when no NER model is available, and expose the status
so the UI/CLI can show "mode degrade" instead of a silent fallback.

Run from the repo root, no third-party deps:
    python3 -m unittest discover -s tests
"""
import unittest

from indice.indice_core import CorrelationEngine

BASE = {"labels": {}, "lexicon": [], "patterns": [],
        "links": [], "hypotheses": [], "alert_rules": []}


class FakeNER:
    """A stand-in open extractor (as GLiNER or a biomedical NER would be)."""
    def extract(self, text):
        i = text.find("Ali")
        if i < 0:
            return []
        return [{"start": i, "end": i + 3, "label": "PERSON",
                 "canonical": "ALI", "display": "Ali"}]


class NERExtractorTest(unittest.TestCase):

    def test_injected_extractor_is_used(self):
        eng = CorrelationEngine(BASE, extractor=FakeNER())
        out = eng.analyze_utterance("Jean a vu Ali au Plateau.")
        self.assertEqual(eng.ner_status, "injected")
        self.assertIn("ALI", eng.entities)             # injected span became an entity
        self.assertEqual(out["warnings"], [])          # no degradation

    def test_absent_model_warns_and_continues(self):
        # No spaCy model in this environment -> degraded, but still works.
        eng = CorrelationEngine(BASE, use_ner=True)
        out = eng.analyze_utterance("un texte quelconque")
        self.assertEqual(eng.ner_status, "absent")
        self.assertEqual(out["summary"]["ner_status"], "absent")
        codes = [w["code"] for w in out["warnings"]]
        self.assertIn("ner_unavailable", codes)        # loud, not silent

    def test_disabled_is_silent(self):
        eng = CorrelationEngine(BASE, use_ner=False)
        out = eng.analyze_utterance("un texte quelconque")
        self.assertEqual(eng.ner_status, "disabled")
        self.assertEqual(out["warnings"], [])          # off on purpose -> no warning

    def test_degraded_extraction_still_runs(self):
        # Lexicon + regex must keep working with no NER (a regex selector fires).
        prof = dict(BASE)
        eng = CorrelationEngine(prof, use_ner=True)
        out = eng.analyze_utterance("Ecrire a contact@example.com svp")
        self.assertIn("contact@example.com", eng.entities)   # EMAIL selector, no NER

    def test_injected_extractor_failure_does_not_crash(self):
        class Broken:
            def extract(self, text):
                raise RuntimeError("boom")
        eng = CorrelationEngine(BASE, extractor=Broken())
        # must not raise; extraction degrades gracefully
        out = eng.analyze_utterance("contact@example.com")
        self.assertIn("contact@example.com", eng.entities)


if __name__ == "__main__":
    unittest.main()
