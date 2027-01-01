"""Regression test for the dossier -> events wiring (module B in the app flow).

Checks that dossier_analyze.correlate_events groups sources describing the same event,
keeps provenance, exposes no internal score, and is deterministic regardless of the
sources' order.
"""
import unittest

from indice import dossier_analyze


def _dossier(order=(0, 1, 2)):
    srcs = [
        {"id": "s1", "title": "Interview", "platform": "interview",
         "published_date": "2025-03-15",
         "raw_text": "Lumina BTP a recu le virement du marche, selon Kassi."},
        {"id": "s2", "title": "Presse", "platform": "presse",
         "published_date": "2025-03-16",
         "raw_text": "Le virement a Lumina BTP pour le marche est confirme."},
        {"id": "s3", "title": "Social", "platform": "social",
         "published_date": "2026-12-07",
         "raw_text": "Ralentissement sur le pont ce matin, rien a voir."},
    ]
    return {"id": "DOS-TEST", "name": "Lumina BTP",
            "sources": [srcs[i] for i in order]}


class DossierEventsTest(unittest.TestCase):

    def test_groups_same_event(self):
        res = dossier_analyze.correlate_events(_dossier())
        groups = sorted(sorted(m["id"] for m in e["members"]) for e in res["events"])
        self.assertEqual(groups, [["s1", "s2"], ["s3"]])

    def test_provenance_and_no_score(self):
        res = dossier_analyze.correlate_events(_dossier())
        for e in res["events"]:
            self.assertTrue(e["sources"])            # provenance kept
            self.assertNotIn("cohesion", e)          # internal score hidden
            self.assertNotIn("score", e)
            for m in e["members"]:                   # members carry readable context
                self.assertIn("date", m)

    def test_order_independent(self):
        a = sorted(sorted(m["id"] for m in e["members"])
                   for e in dossier_analyze.correlate_events(_dossier((0, 1, 2)))["events"])
        b = sorted(sorted(m["id"] for m in e["members"])
                   for e in dossier_analyze.correlate_events(_dossier((2, 0, 1)))["events"])
        self.assertEqual(a, b)

    def test_empty_dossier(self):
        res = dossier_analyze.correlate_events({"id": "D", "name": "x", "sources": []})
        self.assertEqual(res["events"], [])


if __name__ == "__main__":
    unittest.main()
