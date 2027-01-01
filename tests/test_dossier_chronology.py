"""Regression test for the dossier -> facts-chronology wiring.

Checks that dossier_analyze.facts_chronology reads each fact's date from the text
(not the document date) with J = the source's reference date, sorts the facts oldest
first, flags facts about the subject, lists sources whose J is unknown ("detect, else
ask"), accepts a per-source J override, and is deterministic. Offline, no score.
"""
import datetime
import unittest

from indice import dossier_analyze, dossier_export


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


class ImpossibleDatesTest(unittest.TestCase):
    """Impossible calendar dates must never crash any date-parsing path.

    Regression guard for the v0.3.5 crash: a raw date() on "31/02" etc. raised
    ValueError. The fix (moira._safe_date) returns None instead; this locks it at
    the integration level (chronology + export), where the released bug surfaced."""

    IMPOSSIBLE = ("Le 31/02/2024, puis le 30/02/2025 et le 29/02/2025. "
                  "Vu le 31 fevrier 2024, le 32/01/2024 et le 15/13/2024. "
                  "Le 31.04.2023 aussi.")

    def _dossier(self):
        return {
            "id": "DOS-BADDATE", "name": "Test",
            "sources": [
                # impossible dates in the text AND an impossible production date J
                {"id": "s1", "title": "Source", "published_date": "2024-02-30",
                 "raw_text": self.IMPOSSIBLE},
            ],
        }

    def test_chronology_does_not_crash(self):
        res = dossier_analyze.facts_chronology(self._dossier(), {"s1": "2025-02-30"}, "Test")
        # no impossible date leaks in as a dated fact; every start is a real ISO day
        for e in res["timeline"]:
            datetime.date.fromisoformat(e["start"])   # raises if not a valid day

    def test_export_does_not_crash(self):
        res = dossier_analyze.facts_chronology(self._dossier(), {}, "Test")
        analysis = {"entities": [], "timeline": res["timeline"], "signals": [],
                    "summary": "resume", "chronology": res}
        self.assertTrue(dossier_export.to_markdown(self._dossier(), analysis))
        self.assertTrue(dossier_export.to_pdf(self._dossier(), analysis))


class SubjectParsingTest(unittest.TestCase):
    """Dec 25 review: a multi-word subject must be matched as the whole name, and
    selectors are split on commas, not spaces."""

    def test_multiword_name_stays_one_selector(self):
        self.assertEqual(dossier_analyze._selectors({"name": "Koffi Yao"}, ""), ["Koffi Yao"])

    def test_comma_separates_several_selectors(self):
        self.assertEqual(dossier_analyze._selectors({"name": "Koffi Yao"}, "Lumina BTP, Awa"),
                         ["Koffi Yao", "Lumina BTP", "Awa"])

    def test_dash_title_separator_splits(self):
        # a dash separates a title from its subject; the name itself keeps its spaces
        self.assertEqual(dossier_analyze._selectors({"name": "Kouassi \u2014 enqu\u00eate"}, ""),
                         ["Kouassi", "enqu\u00eate"])

    def test_full_name_not_matched_inside_an_email(self):
        # "Koffi Yao" must not be flagged by an address that merely contains "yao"
        sels = dossier_analyze._selectors({"name": "Koffi Yao"}, "")
        self.assertEqual(dossier_analyze._passages_for("Contact : yao@example.com.", sels), [])

    def test_matches_spacing_accent_case_variant(self):
        sels = dossier_analyze._selectors({"name": "Koffi Yao"}, "")
        hits = dossier_analyze._passages_for("Vu koffi  YÀO hier soir.", sels)
        self.assertEqual([p["matched"] for p in hits], [["Koffi Yao"]])


class SentenceSplitterTest(unittest.TestCase):
    """Dec 25 review: a dot ends a sentence only before whitespace/end, so emails, URLs
    and numeric dates stay whole (they were cut mid-token before)."""

    def test_email_kept_whole(self):
        parts = dossier_analyze._split_sentences("Ecris a yao@example.com pour Koffi.")
        self.assertEqual(len(parts), 1)                 # not cut at "yao@example."
        self.assertIn("yao@example.com", parts[0])

    def test_numeric_date_kept_whole(self):
        parts = dossier_analyze._split_sentences("Rendez-vous le 14.04.2025 a Abidjan.")
        self.assertEqual(parts, ["Rendez-vous le 14.04.2025 a Abidjan."])

    def test_url_kept_whole(self):
        parts = dossier_analyze._split_sentences("Source https://ex.com/a.b ici.")
        self.assertIn("https://ex.com/a.b", parts[0])

    def test_real_sentence_boundary_still_splits(self):
        parts = dossier_analyze._split_sentences("Premier fait. Second fait.")
        self.assertEqual(parts, ["Premier fait.", "Second fait."])


if __name__ == "__main__":
    unittest.main()
