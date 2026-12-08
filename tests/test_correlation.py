"""Regression tests for event correlation (B) in indice.correlation.

Locks the properties the earlier draft lacked: order-independent clustering
(connected components, not greedy), internal-only score, provenance on every event,
optional geo, and strictly offline (no network import).

Run from the repo root, no third-party deps:
    python3 -m unittest discover -s tests
"""
import os
import unittest

from indice.correlation import (
    Signal, CorrelationOptions, correlate, to_public, pair_score,
)

# Fictional: two reports of the same transfer, plus one unrelated traffic post.
S1 = Signal(id="SIG-1", source="interview", ts="2025-03-15T08:00:00",
            text="Lumina BTP a recu le virement du marche, selon Kassi.",
            entities=["LUMINA BTP", "D. KASSI", "VIREMENT"])
S2 = Signal(id="SIG-2", source="presse", ts="2025-03-16T10:00:00",
            text="Le virement a Lumina BTP pour le marche est confirme.",
            entities=["LUMINA BTP", "VIREMENT", "450 MILLIONS"])
S3 = Signal(id="SIG-3", source="social", ts="2026-12-07T06:15:00",
            text="Ralentissement important sur le pont ce matin.",
            entities=["TRAFIC", "PONT"])

INV = CorrelationOptions.investigation()


class CorrelationTest(unittest.TestCase):

    def test_groups_same_event_separates_unrelated(self):
        events = correlate([S1, S2, S3], INV)
        # S1+S2 are one event; S3 stands alone -> two events total
        self.assertEqual(len(events), 2)
        members = sorted(sorted(e.members) for e in events)
        self.assertEqual(members, [["SIG-1", "SIG-2"], ["SIG-3"]])

    def test_order_independent(self):
        import itertools
        base = [sorted(e.members) for e in correlate([S1, S2, S3], INV)]
        for perm in itertools.permutations([S1, S2, S3]):
            got = sorted(sorted(e.members) for e in correlate(list(perm), INV))
            self.assertEqual(got, sorted(base))
        # event ids are stable too (chronological), not dependent on input order
        ids_fwd = [e.id for e in correlate([S1, S2, S3], INV)]
        ids_rev = [e.id for e in correlate([S3, S2, S1], INV)]
        self.assertEqual(ids_fwd, ids_rev)

    def test_threshold_splits(self):
        strict = correlate([S1, S2, S3], CorrelationOptions(threshold=0.99,
                                                            half_life_hours=720.0))
        self.assertEqual(len(strict), 3)   # nothing merges under a strict threshold

    def test_provenance_present(self):
        for e in correlate([S1, S2, S3], INV):
            self.assertTrue(e.sources)                 # every event cites its sources
            self.assertEqual(e.size, len(e.members))

    def test_public_output_hides_score(self):
        e = correlate([S1, S2], INV)[0]
        pub = to_public(e)
        self.assertNotIn("cohesion", pub)
        self.assertNotIn("score", pub)
        self.assertIn("sources", pub)
        self.assertIn("members", pub)

    def test_geo_optional_and_used(self):
        # realtime preset: a near pair reporting the same incident clusters; an
        # unrelated post elsewhere stays apart. Exercises the haversine path.
        a = Signal(id="G1", source="x", ts="2026-12-07T06:00:00",
                   text="accident au pont du Plateau", entities=["ACCIDENT", "PLATEAU"],
                   lat=5.326, lon=-4.020)
        b = Signal(id="G2", source="y", ts="2026-12-07T06:10:00",
                   text="accident sur le pont, Plateau", entities=["ACCIDENT", "PLATEAU"],
                   lat=5.330, lon=-4.025)
        far = Signal(id="G3", source="z", ts="2026-12-09T14:00:00",
                     text="greve des transports a Paris", entities=["GREVE", "PARIS"],
                     lat=48.85, lon=2.35)
        events = correlate([a, b, far], CorrelationOptions.realtime())
        members = sorted(sorted(e.members) for e in events)
        self.assertEqual(members, [["G1", "G2"], ["G3"]])

    def test_missing_timestamp_does_not_crash(self):
        a = Signal(id="N1", source="x", text="Lumina BTP marche virement",
                   entities=["LUMINA BTP", "VIREMENT"])
        b = Signal(id="N2", source="y", text="Lumina BTP marche virement",
                   entities=["LUMINA BTP", "VIREMENT"])
        events = correlate([a, b], INV)   # no ts: time dim dropped, semantics remain
        self.assertEqual(len(events), 1)

    def test_module_is_offline(self):
        # guard against a networked embedding API ever creeping back in
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(here, "indice", "correlation.py"),
                  encoding="utf-8") as fh:
            src = fh.read().lower()
        for bad in ("import requests", "import urllib", "import socket",
                    "http://", "https://", "vertex", "openai", "api_key"):
            self.assertNotIn(bad, src)


if __name__ == "__main__":
    unittest.main()
