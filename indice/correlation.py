"""
correlation.py -- event correlation (B): group heterogeneous signals that describe
the SAME event, into a chronology.

Complementary to indice_core's CorrelationEngine, and a different unit of work:
  * the engine (A) scores edges BETWEEN ENTITIES (who is linked to whom);
  * this module (B) groups DOCUMENTS/SIGNALS into EVENTS (which reports are the
    same happening), then orders them in time for the "Date Order" view.

Contract-aligned, like the core:
  * PURE and OFFLINE -- no I/O, no network, ever. Embeddings, if any, are COMPUTED
    OUTSIDE (e.g. a local sentence-transformers model) and injected into Signal.
    This module must never call a hosted embedding API.
  * DETERMINISTIC -- clustering is connected components over the pair graph, so the
    set of events does not depend on the order of the input list.
  * PROVENANCE -- every event carries the sources it was built from.
  * SCORE INTERNAL -- the pair score drives clustering and tie-break ordering only;
    it is never part of the public output (to_public()).

Each dimension (time, space, semantics) contributes only when BOTH signals carry the
data it needs; the weights are renormalized over the available dimensions. So the
same engine serves a pure-text dossier (no coordinates) and a geo OSINT feed.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from math import cos, exp, radians, sin, sqrt, atan2
import re
from typing import Any, Dict, List, Optional, Sequence

_LN2 = 0.6931471805599453


# ----------------------------------------------------------------------------- #
@dataclass
class Signal:
    """One raw item to correlate: a transcript line, an article, a post, a doc."""
    id: str
    source: str                                  # e.g. "interview_1", "presse"
    text: str = ""
    ts: Any = None                               # ISO str or datetime (optional)
    entities: Sequence[str] = field(default_factory=list)   # canonical entities
    lat: Optional[float] = None
    lon: Optional[float] = None
    location_name: str = ""
    embedding: Optional[Sequence[float]] = None  # injected, local; never computed here


@dataclass
class CorrelationOptions:
    w_time: float = 0.35
    w_space: float = 0.30
    w_sem: float = 0.35
    half_life_hours: float = 72.0
    radius_km: float = 25.0
    threshold: float = 0.50          # pair score at/above which two signals are linked

    @classmethod
    def realtime(cls) -> "CorrelationOptions":
        # live urban incident: minutes/hours apart, same neighbourhood
        return cls(half_life_hours=4.0, radius_km=5.0, threshold=0.55)

    @classmethod
    def investigation(cls) -> "CorrelationOptions":
        # retrospective / interview: days apart, city scale
        return cls(half_life_hours=720.0, radius_km=100.0, threshold=0.50)


@dataclass
class Event:
    id: str
    ts: Optional[str]            # earliest member timestamp (ISO), or None
    members: List[str]           # signal ids, chronological
    sources: List[str]           # distinct sources -- provenance
    entities: List[str]          # merged canonical entities, sorted
    size: int
    cohesion: float = 0.0        # INTERNAL only -- never surface as a number


# ----------------------------------------------------------------------------- #
def _to_dt(ts) -> Optional[datetime]:
    if ts is None:
        return None
    if isinstance(ts, datetime):
        return ts
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except Exception:
        return None


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    r = 6371.0
    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return r * 2 * atan2(sqrt(a), sqrt(1 - a))


def _temporal(a: Signal, b: Signal, half_life_hours: float) -> Optional[float]:
    da, db = _to_dt(a.ts), _to_dt(b.ts)
    if da is None or db is None:
        return None
    dh = abs((da - db).total_seconds()) / 3600.0
    return exp(-_LN2 * dh / max(half_life_hours, 1e-6))


def _spatial(a: Signal, b: Signal, radius_km: float) -> Optional[float]:
    if None in (a.lat, a.lon, b.lat, b.lon):
        return None
    return exp(-_LN2 * haversine_km(a.lat, a.lon, b.lat, b.lon) / max(radius_km, 1e-6))


def _jaccard(x: set, y: set) -> float:
    return len(x & y) / len(x | y) if (x or y) else 0.0


def _cosine(u: Sequence[float], v: Sequence[float]) -> float:
    if not u or not v or len(u) != len(v):
        return 0.0
    dot = sum(p * q for p, q in zip(u, v))
    nu = sqrt(sum(p * p for p in u))
    nv = sqrt(sum(q * q for q in v))
    return max(0.0, dot / (nu * nv)) if nu and nv else 0.0


def _tokens(text: str) -> set:
    return set(re.findall(r"[a-zà-ÿ0-9]{4,}", (text or "").lower()))


def _semantic(a: Signal, b: Signal) -> Optional[float]:
    ea = {str(e).lower().strip() for e in a.entities}
    eb = {str(e).lower().strip() for e in b.entities}
    j_ent = _jaccard(ea, eb)
    if a.embedding is not None and b.embedding is not None:
        return 0.65 * _cosine(a.embedding, b.embedding) + 0.35 * j_ent
    if not ea and not eb:
        # no entities on either side: fall back to lexical overlap only
        j_txt = _jaccard(_tokens(a.text), _tokens(b.text))
        return j_txt if (a.text or b.text) else None
    j_txt = _jaccard(_tokens(a.text), _tokens(b.text))
    return 0.60 * j_ent + 0.40 * j_txt


def pair_score(a: Signal, b: Signal, opt: CorrelationOptions) -> float:
    """Composite similarity in [0, 1], renormalized over AVAILABLE dimensions.

    INTERNAL: drives clustering and ordering only, never shown to the analyst.
    """
    dims = [(opt.w_time, _temporal(a, b, opt.half_life_hours)),
            (opt.w_space, _spatial(a, b, opt.radius_km)),
            (opt.w_sem, _semantic(a, b))]
    num = sum(w * s for w, s in dims if s is not None)
    den = sum(w for w, s in dims if s is not None)
    return (num / den) if den > 0 else 0.0


# ----------------------------------------------------------------------------- #
class _UnionFind:
    def __init__(self, items):
        self.parent = {x: x for x in items}

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, x, y):
        rx, ry = self.find(x), self.find(y)
        if rx != ry:
            # deterministic root: smaller id wins, independent of union order
            lo, hi = sorted((rx, ry))
            self.parent[hi] = lo


def correlate(signals: Sequence[Signal],
              opt: Optional[CorrelationOptions] = None) -> List[Event]:
    """Group signals into chronologically ordered events.

    Deterministic: the set of events and their membership do not depend on the order
    of `signals` (connected components over the pair graph). Pure and offline.
    """
    opt = opt or CorrelationOptions()
    sigs = list(signals)
    by_id = {s.id: s for s in sigs}
    uf = _UnionFind(list(by_id.keys()))
    scores: Dict[frozenset, float] = {}

    n = len(sigs)
    for i in range(n):
        for j in range(i + 1, n):
            sc = pair_score(sigs[i], sigs[j], opt)
            if sc >= opt.threshold:
                scores[frozenset((sigs[i].id, sigs[j].id))] = sc
                uf.union(sigs[i].id, sigs[j].id)

    # gather components
    comps: Dict[str, List[str]] = {}
    for sid in by_id:
        comps.setdefault(uf.find(sid), []).append(sid)

    events: List[Event] = []
    for members in comps.values():
        ms = [by_id[m] for m in members]
        ms.sort(key=lambda s: (_to_dt(s.ts) or datetime.max, s.id))  # chronological
        ids = [s.id for s in ms]
        intra = [scores[frozenset((a, b))]
                 for idx, a in enumerate(ids) for b in ids[idx + 1:]
                 if frozenset((a, b)) in scores]
        cohesion = round(sum(intra) / len(intra), 4) if intra else 0.0
        ents = sorted({str(e) for s in ms for e in s.entities})
        srcs = sorted({s.source for s in ms})
        first = _to_dt(ms[0].ts)
        events.append(Event(
            id="",  # assigned after global sort
            ts=first.isoformat() if first else None,
            members=ids, sources=srcs, entities=ents, size=len(ids),
            cohesion=cohesion,
        ))

    # order events chronologically (undated last), then assign stable ids
    events.sort(key=lambda e: (e.ts is None, e.ts or "", e.members[0]))
    for idx, e in enumerate(events, 1):
        e.id = f"EVT-{idx:04d}"
    return events


def to_public(event: Event) -> Dict[str, Any]:
    """Public shape for the UI: no score, no cohesion -- provenance kept."""
    return {"id": event.id, "ts": event.ts, "size": event.size,
            "members": list(event.members), "sources": list(event.sources),
            "entities": list(event.entities)}
