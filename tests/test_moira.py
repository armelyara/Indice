"""Regression tests for the fact-date resolver (indice.moira).

Locks the validated resolution order and the FR/CI lexicon decisions: blacklist
(figurative) never dated, absolute ignores J, known events, relative-to-document
from J, vague/old -> 'ancien' (no date). Deterministic and offline.
"""
import unittest

from indice.moira import resolve
from indice.packs import load_temporal_pack

_LEX, _EV = load_temporal_pack()


def one(txt, J=None):
    facts, _ = resolve(txt, J, lexicon=_LEX, events=_EV)
    return facts


class TemporalTest(unittest.TestCase):

    def test_absolute_ignores_J(self):
        f = one("signe le 14 avril 2025", J="2000-01-01")[0]
        self.assertEqual((f.start, f.end, f.method), ("2025-04-14", "2025-04-14", "absolute"))

    def test_relative_weeks_from_J(self):
        f = one("ca fait deux semaines qu'il est parti", "2025-04-15")[0]
        self.assertEqual((f.start, f.method), ("2025-04-01", "relative_doc"))

    def test_relative_months_calendar(self):
        f = one("ca fait 3 mois", "2025-04-15")[0]
        self.assertEqual(f.start, "2025-01-15")       # calendar months, not 90 days

    def test_known_events(self):
        self.assertEqual(one("le coup d'Etat de 99")[0].start, "1999-12-24")
        self.assertEqual(one("quand on a leve Gbagbo")[0].start, "2011-04-11")
        hi = one("les tueries de l'Hotel Ivoire")[0]
        self.assertEqual((hi.start, hi.end, hi.kind), ("2004-11-04", "2004-11-06", "evenement"))

    def test_blacklist_figurative_not_dated(self):
        self.assertEqual(one("ce n'est pas l'enfant ne avant-hier", "2025-05-10"), [])

    def test_literal_avanthier_still_dated(self):
        # the blacklist must NOT kill a genuine "avant-hier"
        f = one("il est venu avant-hier", "2025-04-15")[0]
        self.assertEqual(f.start, "2025-04-13")

    def test_vague_old_is_ancien(self):
        f = one("il y a longtemps, ca s'est passe", "2025-05-10")[0]
        self.assertEqual((f.start, f.end, f.kind), (None, None, "ancien"))

    def test_an_dernier_full_year(self):
        f = one("c'etait l'an dernier", "2025-05-10")[0]
        self.assertEqual((f.start, f.end), ("2024-01-01", "2024-12-31"))

    def test_weekend_is_fri_to_sun(self):
        f = one("c'etait le week-end", "2025-05-10")[0]   # Saturday
        self.assertEqual((f.start, f.end, f.kind), ("2025-05-09", "2025-05-11", "intervalle"))

    def test_en_semaine_is_mon_to_fri(self):
        f = one("c'etait en semaine", "2025-05-10")[0]
        self.assertEqual((f.start, f.end), ("2025-05-05", "2025-05-09"))

    def test_weekday_past_and_next(self):
        self.assertEqual(one("dimanche dernier", "2025-05-10")[0].start, "2025-05-04")
        self.assertEqual(one("dimanche prochain", "2025-05-10")[0].start, "2025-05-11")

    def test_no_reference_date_skips_relative_keeps_absolute(self):
        facts = one("hier il a signe le 14 avril 2025", J=None)
        starts = {f.start for f in facts}
        self.assertIn("2025-04-14", starts)              # absolute survives
        self.assertFalse(any(f.method == "relative_doc" for f in facts))  # relative skipped

    def test_deterministic(self):
        txt = "le 14 avril 2025 puis ca fait deux semaines et le coup d'Etat de 99"
        a = [(f.start, f.end, f.method) for f in one(txt, "2025-04-15")]
        b = [(f.start, f.end, f.method) for f in one(txt, "2025-04-15")]
        self.assertEqual(a, b)

    def test_a5_before_absolute(self):
        f = one("deux semaines avant le 14 avril 2025")[0]
        self.assertEqual((f.start, f.method), ("2025-03-31", "anchor"))   # anchor - 14j

    def test_a5_after_event(self):
        self.assertEqual(one("deux semaines apres le coup d'Etat de 99")[0].start, "2000-01-07")

    def test_a5_veille_of_event(self):
        self.assertEqual(one("la veille du coup d'Etat de 99")[0].start, "1999-12-23")

    def test_a5_unknown_anchor_not_dated(self):
        # a vaguely-named anchor with no datable reference is left unresolved, not guessed
        self.assertEqual(one("deux semaines apres le conseil des ministres"), [])

    def test_pack_is_the_single_source(self):
        # the pack loads and carries the lexicon + events (no built-in copy in the code)
        self.assertTrue(_LEX and _EV)
        self.assertIn("relative_day", _LEX)
        # and with no lexicon at all, Moira resolves nothing (knowledge lives only in the pack)
        self.assertEqual(resolve("il est venu hier", "2025-04-15", lexicon={}, events=[])[0], [])


class MeasurementSetTest(unittest.TestCase):
    """Locks Moira's measured quality on the French/Ivorian sets (tests/data/moira_cases.json):
    exact match of start and end, precision/recall pooled over all cases."""

    @staticmethod
    def _f1(name):
        import json, os
        path = os.path.join(os.path.dirname(__file__), "data", "moira_cases.json")
        with open(path, encoding="utf-8") as fh:
            s = json.load(fh)["sets"][name]
        tp = fp = fn = 0
        for c in s["cases"]:
            facts, _ = resolve(c["text"], s["J"], lexicon=_LEX, events=_EV)
            preds = [(f.start, f.end) for f in facts if f.start]
            n_anc = sum(1 for f in facts if f.kind == "ancien")
            gold = [tuple(g) for g in c["gold"] if isinstance(g, list)]
            g_anc = sum(1 for g in c["gold"] if isinstance(g, dict))
            hit = 0
            for g in gold:
                if g in preds:
                    preds.remove(g)
                    hit += 1
            tp += hit + min(g_anc, n_anc)
            fp += len(preds) + max(0, n_anc - g_anc)
            fn += (len(gold) - hit) + max(0, g_anc - n_anc)
        p, r = tp / (tp + fp), tp / (tp + fn)
        return 2 * p * r / (p + r)

    def test_main_set(self):
        self.assertGreaterEqual(self._f1("main"), 0.95)

    def test_holdout_set(self):
        self.assertGreaterEqual(self._f1("holdout"), 0.90)

    def test_impossible_date_does_not_crash(self):
        facts, unresolved = resolve("Le 31/02/2024, il a paye.", "2025-06-10", lexicon=_LEX, events=_EV)
        self.assertEqual(facts, [])
        self.assertTrue(unresolved)

    def test_audit_trail(self):
        f = one("Le 05/06/2025 il a encaisse le cheque.", J="2025-06-10")[0]
        self.assertEqual((f.start, f.rule, f.confidence), ("2025-06-05", "abs.dmy_numeric", "moyenne"))
        self.assertIn("ambiguous_order", f.flags)


if __name__ == "__main__":
    unittest.main()
