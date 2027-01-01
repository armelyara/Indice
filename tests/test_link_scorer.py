"""Regression tests for the relationship link scorer (A) in indice_core.

The scorer's whole value is a deterministic, stable ordering of entity-graph edges,
with the weight kept internal (filter + order only). These tests lock that behaviour,
as the core contract requires (determinism; minimum coverage on CorrelationEngine).

Run from the repo root, no third-party deps:
    python3 -m unittest discover -s tests
"""
import unittest

from indice.indice_core import (
    CorrelationEngine, RelEvidence, score_relationships,
)


def _pack(rel_weights=None):
    pack = {
        "labels": {}, "patterns": [], "hypotheses": [], "alert_rules": [],
        "lexicon": [
            {"pattern": "d. kassi", "label": "PERSON", "canonical": "D. KASSI"},
            {"pattern": "lumina btp", "label": "ORG", "canonical": "LUMINA BTP"},
            {"pattern": "fraternite matin", "label": "ORG", "canonical": "FRATERNITE MATIN"},
        ],
        "links": [{"when": "LUMINA BTP", "add": "MARCHE-2025-014",
                   "category": "CONTRACT", "relation": "attributaire"}],
        "cooccurrence": {"labels": ["PERSON", "ORG", "WATCH", "MONEY"], "relation": "co-cite"},
    }
    if rel_weights is not None:
        pack["relationship_weights"] = rel_weights
    return pack


UTTERANCES = [
    "D. Kassi et Lumina BTP au conseil.",
    "Encore D. Kassi avec Lumina BTP.",
    "D. Kassi cite Fraternite Matin en passant.",
]


def _run(pack, watchlist=None):
    eng = CorrelationEngine(pack, watchlist=watchlist, use_ner=False)
    for u in UTTERANCES:
        eng.analyze_utterance(u)
    return eng


class LinkScorerTest(unittest.TestCase):

    def test_deterministic_public_edges(self):
        # Same inputs twice -> identical ordered [[a, b], ...], bit for bit.
        a = _run(_pack(), watchlist=["Lumina BTP"]).relationships
        b = _run(_pack(), watchlist=["Lumina BTP"]).relationships
        self.assertEqual(a, b)

    def test_subject_touching_edges_come_first(self):
        # Edges touching the watchlist subject are ordered ahead of the rest.
        eng = _run(_pack(), watchlist=["Lumina BTP"])
        edges = eng._scored_edges()
        watch_flags = [e.watch for e in edges]
        # every watch edge precedes every non-watch edge
        self.assertEqual(watch_flags, sorted(watch_flags, reverse=True))
        self.assertTrue(watch_flags[0])

    def test_weight_is_internal_only(self):
        # The public payload exposes pairs only -- never the numeric weight.
        out = _run(_pack(), watchlist=["Lumina BTP"]).analyze_utterance("")
        for pair in out["relationships"]:
            self.assertEqual(len(pair), 2)
            self.assertTrue(all(isinstance(x, str) for x in pair))

    def test_high_tau_filters_weak_edges(self):
        # A strict threshold drops the one-off weak co-mention.
        strict = _run(_pack({"tau": 0.9}), watchlist=["Lumina BTP"]).relationships
        self.assertNotIn(["D. KASSI", "FRATERNITE MATIN"], strict)

    def test_watch_edge_survives_below_threshold(self):
        # Even under a very high tau, a subject-touching edge is still surfaced.
        ev = {
            frozenset(("A", "B")): RelEvidence("A", "B", frozenset(("PERSON", "WATCH")),
                                               cooc=1, source_ids={1}, origin="cooccur"),
            frozenset(("C", "D")): RelEvidence("C", "D", frozenset(("PERSON", "ORG")),
                                               cooc=1, source_ids={1}, origin="cooccur"),
        }
        counts = {"A": 1, "B": 1, "C": 1, "D": 1}
        cats = {"A": "PERSON", "B": "WATCH", "C": "PERSON", "D": "ORG"}
        kept = score_relationships(ev, counts, cats, {"tau": 0.99}, watchlist=[])
        pairs = {frozenset((e.a, e.b)) for e in kept}
        self.assertIn(frozenset(("A", "B")), pairs)   # watch edge kept
        self.assertNotIn(frozenset(("C", "D")), pairs)  # plain weak edge dropped

    def test_rule_edge_counts_only_on_mention(self):
        # The rule edge must not inflate while its trigger merely sits in memory:
        # LUMINA BTP appears in 2 of 3 utterances -> cooc == 2, not 3.
        eng = _run(_pack(), watchlist=["Lumina BTP"])
        key = frozenset(("LUMINA BTP", "MARCHE-2025-014"))
        self.assertEqual(eng.rel_evidence[key].cooc, 2)
        self.assertEqual(eng.rel_evidence[key].origin, "rule")

    def test_empty_profile_has_no_edges(self):
        empty = {"labels": {}, "lexicon": [], "patterns": [],
                 "links": [], "hypotheses": [], "alert_rules": []}
        eng = CorrelationEngine(empty, use_ner=False)
        eng.analyze_utterance("rien de particulier ici")
        self.assertEqual(eng.relationships, [])


if __name__ == "__main__":
    unittest.main()
