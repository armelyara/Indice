"""Regression test for the dossier -> facts-chronology wiring.

Checks that dossier_analyze.facts_chronology reads each fact's date from the text
(not the document date) with J = the source's reference date, sorts the facts oldest
first, flags facts about the subject, lists sources whose J is unknown ("detect, else
ask"), accepts a per-source J override, and is deterministic. Offline, no score.
"""
import unittest

from indice import dossier_analyze


def _dossier():
    return {
        "id": "DOS-CHRONO", "name": "Lumina BTP",
        "sources": [
            {"id": "s1", "title": "Interview", "published_date": "2025-04-15",
             "raw_text": ("Lumina BTP a recu le virement il y a deux semaines. "
                          "Le coup d'Etat de 99 n'a rien a voir. "
                          "Ca remonte a il y a longtemps.")},
            {"id": "s2", "title": "Audio sans date", "published_date": "",
             "raw_text": "Il est venu hier pour signer le document."},
            {"id": "s3", "title": "Note", "published_date": "2025-05-10",
             "raw_text": "La reunion a eu lieu le 14 avril 2025."},
        ],
    }


def chrono(ref_dates=None):
    return dossier_analyze.facts_chronology(_dossier(), ref_dates or {}, "Lumina BTP")


class DossierChronologyTest(unittest.TestCase):

    def test_timeline_oldest_first_fact_dates(self):
        starts = [e["start"] for e in chrono()["timeline"]]
        self.assertEqual(starts, ["1999-12-24", "2025-04-01", "2025-04-14"])

    def test_about_subject_flag(self):
        by_start = {e["start"]: e for e in chrono()["timeline"]}
        self.assertTrue(by_start["2025-04-01"]["about_subject"])   # mentions Lumina BTP
        self.assertFalse(by_start["1999-12-24"]["about_subject"])  # the coup sentence

    def test_vague_goes_undated(self):
        res = chrono()
        self.assertEqual(len(res["undated"]), 1)
        self.assertEqual(res["undated"][0]["kind"], "ancien")

    def test_needs_date_when_J_unknown_and_relative(self):
        names = {d["source_id"] for d in chrono()["needs_date"]}
        self.assertIn("s2", names)        # "hier" with no reference date -> must ask

    def test_ref_date_override_resolves_and_clears_ask(self):
        res = chrono({"s2": "2025-06-10"})
        self.assertNotIn("s2", {d["source_id"] for d in res["needs_date"]})
        self.assertIn("2025-06-09", [e["start"] for e in res["timeline"]])  # hier = J-1

    def test_deterministic(self):
        self.assertEqual([e["start"] for e in chrono()["timeline"]],
                         [e["start"] for e in chrono()["timeline"]])


if __name__ == "__main__":
    unittest.main()
