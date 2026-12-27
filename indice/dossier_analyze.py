"""
dossier_analyze.py -- deterministic analysis of a constituted dossier (no LLM).

Given a dossier's saved sources, it:
  * extracts the dated passages mentioning the subject / selectors -- the
    "before/now" juxtaposition the analyst reads to judge coherence, and
  * runs the open-extraction engine over all source texts for entities.

Indice surfaces and aligns; the human judges.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List


def _norm(s: str) -> str:
    """Lowercase, strip accents and collapse whitespace, for tolerant name matching."""
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s).strip()


def _split_sentences(text: str) -> List[str]:
    """Split into sentences. A '.', '!' or '?' ends a sentence only when followed by
    whitespace or end of text, so emails, URLs and dates (14.04.2025) stay whole."""
    parts = re.split(r"(?<=[.!?])\s+|\n+", text or "")
    return [p.strip() for p in parts if p.strip()]


def _selectors(dossier: Dict[str, Any], extra: str) -> List[str]:
    # Selectors are separated by commas, newlines, semicolons or a dash title separator
    # ("Kouassi - enquete") -- never by plain spaces: a multi-word name ("Koffi Yao")
    # stays one selector, matched as the whole name (hyphens in "Jean-Pierre" are kept).
    raw = (dossier.get("name", "") or "") + "\n" + (extra or "")
    out, seen = [], set()
    for t in re.split(r"[,\n;\u2013\u2014]+", raw):
        t = re.sub(r"\s+", " ", t).strip()
        key = _norm(t)
        if len(t) < 3 or not key or key in seen:
            continue
        seen.add(key)
        out.append(t)
    return out


def _passages_for(text: str, selectors: List[str]) -> List[Dict[str, Any]]:
    out = []
    norm_sel = [(sel, _norm(sel)) for sel in selectors]
    for s in _split_sentences(text):
        low = _norm(s)
        hit = sorted({sel for sel, nsel in norm_sel if nsel and nsel in low})
        if hit:
            out.append({"passage": s[:400], "matched": hit})
    return out


def _date_key(d: str) -> str:
    return (d or "").strip() or "9999"  # empty dates sort last


def _passage_date(passage: str) -> str:
    """Read a fact date from the passage text itself (used when the source has no
    published_date). Returns the first absolute-method fact's date -- full day for a
    precise fact, else year-month -- or "" if nothing absolute is found."""
    try:
        from .moira import resolve
        facts, _ = resolve(passage)
    except Exception:
        return ""
    for f in facts:
        if f.method == "absolute" and f.start:
            return f.start if f.kind == "precise" else f.start[:7]
    return ""


def analyze(dossier: Dict[str, Any], extra_selectors: str = "") -> Dict[str, Any]:
    selectors = _selectors(dossier, extra_selectors)
    sources = dossier.get("sources", [])

    # 1) dated juxtaposition passages (oldest first = "avant" -> "maintenant")
    passages: List[Dict[str, Any]] = []
    for src in sources:
        published = src.get("published_date", "")
        for p in _passages_for(src.get("raw_text", ""), selectors):
            # when the source has no published date, fall back to a date read
            # from the passage text itself
            if published:
                date, date_from_text = published, False
            else:
                date, date_from_text = _passage_date(p["passage"]), True
            passages.append({
                "date": date,
                "date_from_text": date_from_text,
                "title": src.get("title", ""),
                "url": src.get("url", ""),
                "platform": src.get("platform", ""),
                "orientation": src.get("orientation", "unknown"),
                "passage": p["passage"],
                "matched": p["matched"],
            })
    passages.sort(key=lambda x: _date_key(x["date"]))

    # 2) entities via the open-extraction engine (deterministic, no spaCy)
    entities: List[Dict[str, Any]] = []
    try:
        from .indice_core import CorrelationEngine
        from . import packs
        try:
            profile = packs.load_domains(["justice"])
        except Exception:
            profile = {"patterns": [], "lexicon": []}
        engine = CorrelationEngine(profile, watchlist=selectors, use_ner=False)
        for src in sources:
            for line in (src.get("raw_text", "") or "").splitlines():
                line = line.strip()
                if line:
                    engine.analyze_utterance(line)
        entities = [{"name": k, "category": v.get("category"), "count": v.get("count")}
                    for k, v in engine.entities.items()]
        entities.sort(key=lambda e: -(e.get("count") or 0))
        entities = entities[:40]
    except Exception:
        entities = []

    return {"selectors": selectors, "sources": len(sources),
            "passages": passages, "entities": entities}


def build_graph(dossier: Dict[str, Any], extra_selectors: str = "") -> Dict[str, Any]:
    # Deterministic {nodes, edges, events} for the interactive view (graph / timeline / files).
    # Reuses analyze() for entities + selectors; co-occurrence is computed from shared sources.
    import itertools
    res = analyze(dossier, extra_selectors)
    selectors = res.get("selectors", [])
    ents = res.get("entities", [])
    sel_low = {s.lower() for s in selectors}
    sources = dossier.get("sources", [])

    low = [(e["name"], (e["name"] or "").lower(), e) for e in ents]
    ent_sources: Dict[str, List[str]] = {e["name"]: [] for e in ents}
    src_entities: Dict[str, List[str]] = {}
    nodes: List[Dict[str, Any]] = []
    events: List[Dict[str, Any]] = []

    for src in sources:
        sid = src.get("id") or ""
        text = (src.get("raw_text") or "").lower()
        present = [name for (name, nlow, _e) in low if nlow and nlow in text]
        src_entities[sid] = present
        for name in present:
            ent_sources[name].append(sid)
        nodes.append({
            "id": "s:" + sid, "kind": "source",
            "label": src.get("title") or src.get("url") or sid,
            "category": src.get("type") or "doc",
            "date": src.get("published_date") or "",
            "orientation": src.get("orientation") or "unknown",
            "url": src.get("url") or "",
            "excerpt": (src.get("raw_text") or "").strip()[:220],
            "entities": present,
        })
        if src.get("published_date"):
            events.append({
                "id": "ev:" + sid, "date": src.get("published_date") or "",
                "label": src.get("title") or sid, "category": src.get("type") or "doc",
                "source_id": sid, "url": src.get("url") or "",
                "orientation": src.get("orientation") or "unknown",
            })

    edges: List[Dict[str, Any]] = []
    eid = 0
    for e in ents:
        nm = e["name"]
        nodes.append({
            "id": "e:" + nm, "kind": "entity", "label": nm,
            "category": e.get("category") or "ENTITY",
            "count": e.get("count") or 0,
            "sources": ent_sources.get(nm, []),
            "is_selector": (nm or "").lower() in sel_low,
        })
        for sid in ent_sources.get(nm, []):
            edges.append({"id": "m%d" % eid, "source": "e:" + nm, "target": "s:" + sid,
                          "kind": "mention", "weight": 1})
            eid += 1

    pair_count: Dict[Any, int] = {}
    pair_src: Dict[Any, List[str]] = {}
    for sid, names in src_entities.items():
        for a, b in itertools.combinations(sorted(set(names)), 2):
            pair_count[(a, b)] = pair_count.get((a, b), 0) + 1
            pair_src.setdefault((a, b), []).append(sid)
    # Keep only REAL links: score the co-occurrences and drop those below threshold.
    # A weak link between two otherwise-frequent entities is noise; the subject's own
    # links are always kept (watchlist). The internal score only filters -- the number
    # shown on an edge stays the raw co-occurrence count, no score is exposed.
    from .indice_core import RelEvidence, score_relationships
    counts = {e["name"]: (e.get("count") or len(ent_sources.get(e["name"], [])) or 1) for e in ents}
    categories = {e["name"]: (e.get("category") or "") for e in ents}
    evidence = {(a, b): RelEvidence(a=a, b=b,
                    labels=frozenset({categories.get(a, ""), categories.get(b, "")}),
                    cooc=w, source_ids=set(pair_src[(a, b)]), origin="cooccur")
                for (a, b), w in pair_count.items()}
    for se in score_relationships(evidence, counts, categories, watchlist=selectors):
        edges.append({"id": "c%d" % eid, "source": "e:" + se.a, "target": "e:" + se.b,
                      "kind": "cooccur", "weight": pair_count.get((se.a, se.b), 1),
                      "provenance": se.sources})
        eid += 1

    events.sort(key=lambda x: (x.get("date") or "9999"))
    return {
        "dossier_id": dossier.get("id"),
        "name": dossier.get("name"),
        "selectors": selectors,
        "counts": {"entities": len(ents), "sources": len(sources),
                   "cooccur_edges": sum(1 for e in edges if e.get("kind") == "cooccur"), "events": len(events)},
        "nodes": nodes, "edges": edges, "events": events,
    }


# Cap sources per correlation pass (pairwise cost is O(n^2); bounded input per protocol).
_MAX_CORR_SOURCES = 300


def correlate_events(dossier: Dict[str, Any], extra_selectors: str = "") -> Dict[str, Any]:
    """Group the dossier's sources into dated events (module B).

    Deterministic and offline: reuses analyze() for the entity set, turns each source
    into a Signal (text + date + the entities present in it), and clusters sources that
    describe the same event. Provenance is preserved: each event lists its member
    sources. No network, no embeddings are computed here (semantics fall back to
    entity/lexical overlap); a local embedding may be injected upstream later.
    """
    from .correlation import Signal, CorrelationOptions, correlate, to_public

    res = analyze(dossier, extra_selectors)
    ent_low = [(e["name"], (e.get("name") or "").lower()) for e in res.get("entities", [])]
    all_sources = dossier.get("sources", [])
    sources = all_sources[:_MAX_CORR_SOURCES]

    meta: Dict[str, Dict[str, Any]] = {}
    signals: List[Any] = []
    for src in sources:
        sid = src.get("id") or ""
        text = src.get("raw_text") or ""
        low = text.lower()
        present = [name for (name, nlow) in ent_low if nlow and nlow in low]
        meta[sid] = {
            "title": src.get("title") or src.get("url") or sid,
            "date": src.get("published_date") or "",
            "platform": src.get("platform") or "",
            "url": src.get("url") or "",
        }
        signals.append(Signal(
            id=sid,
            source=src.get("platform") or src.get("title") or sid,
            text=text,
            ts=(src.get("published_date") or None),
            entities=present,
        ))

    events = correlate(signals, CorrelationOptions.investigation())
    out = []
    for ev in events:
        pub = to_public(ev)                       # no internal score is exposed
        pub["members"] = [{"id": m, **meta.get(m, {})} for m in ev.members]
        out.append(pub)

    return {
        "dossier_id": dossier.get("id"),
        "name": dossier.get("name"),
        "selectors": res.get("selectors", []),
        "counts": {"sources": len(sources), "events": len(out),
                   "truncated": len(all_sources) > _MAX_CORR_SOURCES},
        "events": out,
    }


def facts_chronology(dossier: Dict[str, Any], ref_dates: Dict[str, str] = None,
                     extra_selectors: str = "") -> Dict[str, Any]:
    """Timeline of the FACTS stated in the sources -- not the documents' own dates.

    For each source the fact-date resolver reads the date of each fact from the text,
    using J = the source's reference date (its author's "now"): taken from
    published_date, or overridden per source via ref_dates (the analyst's answer in the
    "detect, else ask" flow -- e.g. the interview date of an audio, which is not its
    reception date). Deterministic and offline. No score is exposed; each fact keeps its
    sentence and its source, and is flagged about_subject when it mentions a selector or
    a known entity, so the UI can filter the subject's own chronology from the rest.
    """
    from .moira import resolve, needs_reference
    from .packs import load_temporal_pack
    lex, ev = load_temporal_pack()

    ref_dates = ref_dates or {}
    res = analyze(dossier, extra_selectors)
    selectors = res.get("selectors", [])
    sel_ent_low = sorted({x for x in (
        [_norm(s) for s in selectors]
        + [_norm(e.get("name")) for e in res.get("entities", [])]) if x})

    all_sources = dossier.get("sources", [])
    sources = all_sources[:_MAX_CORR_SOURCES]

    timeline: List[Dict[str, Any]] = []
    undated: List[Dict[str, Any]] = []
    needs_date: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []

    for src in sources:
        sid = src.get("id") or ""
        text = src.get("raw_text") or ""
        title = src.get("title") or src.get("url") or sid
        url = src.get("url") or ""
        J = ref_dates.get(sid) or src.get("published_date") or None

        facts, unres = resolve(text, J, lexicon=lex, events=ev, source=sid)
        if J is None and needs_reference(text, lex):
            needs_date.append({"source_id": sid, "title": title})
        for u in unres:
            unresolved.append({"source_id": sid, "snippet": u})

        for f in facts:
            low = _norm(f.span)
            entry = {
                "start": f.start, "end": f.end, "kind": f.kind, "method": f.method,
                "rule": f.rule, "confidence": f.confidence, "flags": f.flags, "anchor": f.anchor,
                "expression": f.expression, "text": f.span,
                "source_id": sid, "source_title": title, "url": url,
                "ref_date": J,
                "about_subject": any(x in low for x in sel_ent_low),
            }
            (undated if f.start is None else timeline).append(entry)

    # oldest first; ties broken by end date then source for stable order
    timeline.sort(key=lambda e: (e["start"], e["end"] or e["start"], e["source_id"]))
    return {
        "dossier_id": dossier.get("id"),
        "name": dossier.get("name"),
        "selectors": selectors,
        "timeline": timeline,
        "undated": undated,
        "needs_date": needs_date,
        "unresolved": unresolved[:50],
        "counts": {"sources": len(sources), "facts": len(timeline),
                   "undated": len(undated), "needs_date": len(needs_date),
                   "truncated": len(all_sources) > _MAX_CORR_SOURCES},
    }


def date_form(dossier: Dict[str, Any]) -> Dict[str, Any]:
    """Backing data for the combined date form at dossier constitution.

    Reception date is automatic (created_at), never asked. For the facts period and each
    source's production date J, Indice reads the sources once; this returns what it found
    and what is still missing, so the UI asks ONLY the missing fields (both together when
    both are missing). 'Unknown' is always an option -- the form never blocks.
    """
    res = facts_chronology(dossier)
    # suggested facts period = span of the dates Indice is sure about (absolute / event)
    anchored = [f for f in res.get("timeline", []) if f.get("method") in ("absolute", "event") and f.get("start")]
    starts = sorted(f["start"] for f in anchored)
    ends = sorted((f.get("end") or f["start"]) for f in anchored)
    suggested = {"start": starts[0] if starts else "", "end": ends[-1] if ends else ""}
    needs = {d["source_id"] for d in res.get("needs_date", [])}
    sources = [{
        "id": s.get("id"),
        "title": s.get("title") or s.get("url") or s.get("id"),
        "j": s.get("published_date") or "",            # production date, if known
        "needs_j": (s.get("id") in needs),             # relative wording but no J detected
    } for s in dossier.get("sources", [])]
    return {
        "dossier_id": dossier.get("id"),
        "facts_start": dossier.get("facts_start", ""),
        "facts_end": dossier.get("facts_end", ""),
        "facts_unknown": bool(dossier.get("facts_unknown")),
        "finalized": bool(dossier.get("dates_finalized")),
        "suggested": suggested,
        "sources": sources,
    }
