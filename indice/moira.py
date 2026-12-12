"""
moira.py -- Moira, the fact-date resolver (chronologie des faits).

Turns a source text into dated facts: for each temporal mention, it computes the
date of the FACT (not the date of the document). Pure, offline, deterministic.
Nothing is sent anywhere; the lexicon and the known-events table are DATA (a pack),
not code, and can be swapped via resolve(lexicon=..., events=...).

Resolution order, safest first (validated design):
  1. blacklist (figurative, e.g. "ne avant-hier") -> never dated
  2. absolute date ("14 avril 2025")              -> ignores J
  3. known event ("le coup d'Etat de 99")         -> events table
  4. relative to the document ("ca fait deux semaines", "le week-end")  -> from J
  5. relative to another fact ("la veille du conseil")  -> only if anchor dated (later)
  6. vague/old ("il y a longtemps", "ca fait des mois") -> kind "ancien", no date
  7. nothing matches -> not dated; the token is flagged as unresolved for the lexicon

J (the reference date) is the speaker's "now". It is detected or, when it can't be,
asked to the analyst by the app layer -- this module just receives it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple


# --------------------------------------------------------------------------- #
@dataclass
class DatedFact:
    span: str                 # the sentence the fact was read from
    expression: str           # the raw temporal expression ("ca fait deux semaines")
    start: Optional[str]      # ISO date, or None (ancien/undetermined)
    end: Optional[str]        # ISO date; start==end means a single day
    kind: str                 # precise | intervalle | flou | ancien | evenement
    method: str               # absolute | event | relative_doc | ancien
    source: str = ""          # provenance (source id)


# --------------------------------------------------------------------------- #
# Lexicon and events = DATA (ship in the pack; override via resolve(...)).
_MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
           "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
           "decembre": 12}
_WEEKDAYS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4,
             "samedi": 5, "dimanche": 6}
_NUMWORDS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
             "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12}

DEFAULT_LEXICON: Dict[str, Any] = {
    # figurative: appear temporal, carry no date -> suppress
    "blacklist": [r"ne\s+avant-?hier", r"depuis\s+mathusalem"],
    # exact offsets from J, in days
    "relative_day": {
        "aujourd'hui": 0, "ce jour": 0,
        "hier": -1, "avant-hier": -2, "avant hier": -2,
        "demain matin": 1, "demain": 1, "apres-demain": 2, "apres demain": 2,
        "le lendemain": 1, "le surlendemain": 2,
    },
    # vague/old -> kind "ancien", no date
    "ancien": [r"il y a longtemps", r"depuis longtemps", r"ca fait des mois",
               r"ca fait des annees", r"ca fait des lustres", r"des lustres"],
    "weekend": [r"le week-?end", r"weekend"],      # VEN..DIM nearest before J
    "ensemaine": [r"en semaine"],                   # LUN..VEN of J's week
}

# each: (compiled regex, start ISO or None, end ISO or None, kind)
DEFAULT_EVENTS: List[Tuple[Any, Optional[str], Optional[str], str]] = [
    (r"coup d'?etat(?: de)? (?:99|1999)|coup d'?etat", "1999-12-24", "1999-12-24", "evenement"),
    (r"(?:chute|arrestation|capture) de gbagbo|(?:leve|enleve).{0,12}gbagbo|gbagbo en avril",
     "2011-04-11", "2011-04-11", "evenement"),
    (r"hotel ivoire", "2004-11-04", "2004-11-06", "evenement"),
    (r"elections? (?:de )?2010|fin des elections 2010", "2010-11-28", "2011-04-11", "evenement"),
    (r"la rebellion|la guerre", "2002-09-19", "2011-04-11", "evenement"),
    (r"inondations?", None, None, "inondation"),   # rainy season; year from context
]
_RAINY_START, _RAINY_END = (5, 1), (10, 31)        # broad rainy-season window (M,D)


# --------------------------------------------------------------------------- #
def pack_from_json(data):
    """Pure: turn a parsed temporal pack (JSON dict) into (lexicon, events).

    The app layer does the file I/O and passes the already-parsed data here (keeps the
    core free of I/O). Returns the shapes resolve() expects; events become
    (pattern, start, end, kind) tuples. Missing pieces fall back to the built-in defaults."""
    data = data or {}
    lex = data.get("lexicon") or DEFAULT_LEXICON
    ev_raw = data.get("events")
    if ev_raw is None:
        events = DEFAULT_EVENTS
    else:
        events = [(e.get("pattern", ""), e.get("start"), e.get("end"), e.get("kind", "evenement"))
                  for e in ev_raw]
    return lex, events


# --------------------------------------------------------------------------- #
def _strip(s: str) -> str:
    """Lowercase + strip accents, so rules are written once."""
    s = s.lower()
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")


def _to_date(v) -> Optional[date]:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = str(v)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _ref_day(ref_date) -> Optional[date]:
    """J is a single day; if an interval (start, end) is given, use its end
    (the speaker's 'now' is the latest point)."""
    if isinstance(ref_date, (tuple, list)) and ref_date:
        return _to_date(ref_date[-1])
    return _to_date(ref_date)


def _iso(d: date) -> str:
    return d.isoformat()


def _add_months(d: date, delta: int) -> date:
    m = d.month - 1 + delta
    y = d.year + m // 12
    m = m % 12 + 1
    last = [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30,
            31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


def _month_last(y: int, m: int) -> int:
    return [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30,
            31, 31, 30, 31, 30, 31][m - 1]


def _sentences(text: str) -> List[str]:
    return [s.strip() for s in re.split(r"[.!?\n]+", text or "") if s.strip()]


# --------------------------------------------------------------------------- #
# A candidate is (priority, start_char, end_char, builder) where builder() -> dict
def resolve(text: str, ref_date=None, lexicon: Optional[Dict[str, Any]] = None,
            events=None, source: str = "") -> Tuple[List[DatedFact], List[str]]:
    """Return (dated_facts, unresolved_snippets). Deterministic and offline."""
    lex = lexicon or DEFAULT_LEXICON
    ev = events if events is not None else DEFAULT_EVENTS
    J = _ref_day(ref_date)
    facts: List[DatedFact] = []
    unresolved: List[str] = []

    rel_day = lex.get("relative_day", {})
    # longest expressions first so "demain matin" wins over "demain"
    rel_keys = sorted(rel_day.keys(), key=len, reverse=True)

    for sent in _sentences(text):
        low = _strip(sent)
        cand: List[Tuple[int, int, int, Any]] = []

        # 0. blacklist -> suppressed character ranges (never produce a fact)
        suppressed: List[Tuple[int, int]] = []
        for pat in lex.get("blacklist", []):
            for m in re.finditer(pat, low):
                suppressed.append((m.start(), m.end()))

        def free(a: int, b: int) -> bool:
            return not any(a < se and ss < b for ss, se in suppressed)

        def add(pri, m, build):
            cand.append((pri, m.start(), m.end(), build))

        # 1. absolute dates
        for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b", low):
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= mo <= 12 and 1 <= d <= 31:
                add(1, m, lambda d=d, mo=mo, y=y: _day(date(y, mo, d), "absolute"))
        mon = "|".join(_MONTHS)
        for m in re.finditer(r"\b(\d{1,2})\s+(" + mon + r")\s+(\d{4})\b", low):
            d, mo, y = int(m.group(1)), _MONTHS[m.group(2)], int(m.group(3))
            add(1, m, lambda d=d, mo=mo, y=y: _day(date(y, mo, d), "absolute"))
        for m in re.finditer(r"\b(" + mon + r")\s+(\d{4})\b", low):
            mo, y = _MONTHS[m.group(1)], int(m.group(2))
            add(1, m, lambda mo=mo, y=y: _interval(date(y, mo, 1), date(y, mo, _month_last(y, mo)), "flou", "absolute"))

        # 2. known events
        for pat, s0, e0, kind in ev:
            for m in re.finditer(pat, low):
                if kind == "inondation":
                    add(2, m, lambda m=m: _rainy(low, J))
                else:
                    # a known event stays kind "evenement" whether it lasts one day or several
                    add(2, m, lambda s0=s0, e0=e0: _interval(_to_date(s0), _to_date(e0),
                        "evenement", "event"))

        # A5. relative to ANOTHER fact: "(N unit) (avant|apres) <anchor>" and
        # "la veille / le lendemain de <anchor>". The anchor's date comes from an absolute
        # date or a known event in the trailing text; a vaguely-named anchor with no datable
        # reference is left unresolved (honest -- not guessed). Works without J.
        _numI = r"\d+|" + "|".join(_NUMWORDS)
        for m in re.finditer(r"\b(" + _numI + r")\s+(jour|semaine|mois|an|annee)s?\s+(avant|apres)\b", low):
            anc = _anchor_find(low[m.end():m.end() + 60], mon, ev, J)
            if anc:
                _rs, _re, (ad, bd) = anc
                sign = -1 if m.group(3) == "avant" else 1
                base = ad if sign < 0 else bd
                d = _shift(base, _num_val(m.group(1)), m.group(2), sign)
                cand.append((1, m.start(), m.end() + _re, (lambda d=d: _day(d, "anchor"))))
        for m in re.finditer(r"\b(la veille|le lendemain)\s+(?:du |de la |de l'|de |des )", low):
            anc = _anchor_find(low[m.end():m.end() + 60], mon, ev, J)
            if anc:
                _rs, _re, (ad, bd) = anc
                d = (ad - timedelta(days=1)) if "veille" in m.group(1) else (bd + timedelta(days=1))
                cand.append((1, m.start(), m.end() + _re, (lambda d=d: _day(d, "anchor"))))

        # 6 (vague/old) -- added early as candidate but LOW priority
        for pat in lex.get("ancien", []):
            for m in re.finditer(pat, low):
                add(7, m, lambda: {"start": None, "end": None, "kind": "ancien", "method": "ancien"})

        if J is not None:
            # 3. relative amount: "il y a / ca fait N unite"
            num = r"(\d+|" + "|".join(_NUMWORDS) + r")"
            for m in re.finditer(r"(?:il y a|ca fait)\s+" + num + r"\s+(jour|semaine|mois|an|annee)s?\b", low):
                q = m.group(1)
                n = int(q) if q.isdigit() else _NUMWORDS[q]
                unit = m.group(2)
                add(3, m, lambda n=n, unit=unit: _back(J, n, unit))

            # 4. relative day words
            for k in rel_keys:
                off = rel_day[k]
                for m in re.finditer(re.escape(_strip(k)), low):
                    add(4, m, lambda off=off: _day(J + timedelta(days=off), "relative_doc"))
            # week-end / en semaine
            for pat in lex.get("weekend", []):
                for m in re.finditer(pat, low):
                    add(4, m, lambda: _weekend(J))
            for pat in lex.get("ensemaine", []):
                for m in re.finditer(pat, low):
                    add(4, m, lambda: _week_lun_ven(J))
            # weekday prochain / passe / sur-prochain / bare
            wd = "|".join(_WEEKDAYS)
            for m in re.finditer(r"\b(" + wd + r")\s+(sur-prochain|prochain|passe|dernier)\b", low):
                add(4, m, lambda m=m: _weekday_rel(J, _WEEKDAYS[m.group(1)], m.group(2)))
            for m in re.finditer(r"\b(" + wd + r")\b(?!\s+(?:sur-prochain|prochain|passe|dernier))", low):
                add(5, m, lambda m=m: _weekday_rel(J, _WEEKDAYS[m.group(1)], "passe"))
            # month period: debut/mi/fin/courant + month (+ optional year)
            for m in re.finditer(r"\b(debut|mi|fin|courant)[ -]?(" + mon + r")(?:\s+(\d{4}))?\b", low):
                add(5, m, lambda m=m: _month_part(m.group(1), _MONTHS[m.group(2)],
                                                  int(m.group(3)) if m.group(3) else _recent_year(J, _MONTHS[m.group(2)])))
            # "en avril" / "avril" alone (no year) -> most recent April <= J
            for m in re.finditer(r"\ben\s+(" + mon + r")\b(?!\s+\d{4})", low):
                mo = _MONTHS[m.group(1)]
                add(6, m, lambda mo=mo: _whole_month(_recent_year(J, mo), mo))
            # "l'an dernier" / "l'annee derniere/passee"
            for m in re.finditer(r"l'?an(?:nee)? (?:dernier|derniere|passee|passe)", low):
                add(6, m, lambda: _interval(date(J.year - 1, 1, 1), date(J.year - 1, 12, 31), "flou", "relative_doc"))

        # resolve candidates greedily by priority, then position; skip suppressed/overlapping
        taken: List[Tuple[int, int]] = []
        for pri, a, b, build in sorted(cand, key=lambda c: (c[0], c[1], -(c[2] - c[1]))):
            if not free(a, b):
                continue
            if any(a < te and ts < b for ts, te in taken):
                continue
            d = build()
            taken.append((a, b))
            facts.append(DatedFact(span=sent, expression=sent[a:b], start=d["start"],
                                   end=d["end"], kind=d["kind"], method=d["method"], source=source))

        # unresolved heuristic: a year / month / weekday token that produced nothing
        for m in re.finditer(r"\b(\d{4}|" + mon + r"|" + "|".join(_WEEKDAYS) + r")\b", low):
            if free(m.start(), m.end()) and not any(ts <= m.start() < te for ts, te in taken):
                unresolved.append(sent)
                break

    return facts, unresolved


def needs_reference(text: str, lexicon: Optional[Dict[str, Any]] = None) -> bool:
    """True if the text carries date expressions that only J can resolve (relative to
    the document). Drives the app's 'detect, else ask J' flow: when J is unknown and
    this is True, the analyst must supply the reference date before the chronology."""
    lex = lexicon or DEFAULT_LEXICON
    low = _strip(text or "")
    num = r"(?:\d+|" + "|".join(_NUMWORDS) + r")"
    pats = [re.escape(_strip(k)) for k in lex.get("relative_day", {})]
    pats += lex.get("weekend", []) + lex.get("ensemaine", [])
    pats += [r"(?:il y a|ca fait)\s+" + num + r"\s+(?:jour|semaine|mois|an|annee)s?",
             r"\b(?:" + "|".join(_WEEKDAYS) + r")\b",
             r"l'?an(?:nee)? (?:dernier|derniere|passee|passe)"]
    return any(re.search(pp, low) for pp in pats)


# ---- builders (return dict start/end/kind/method) ------------------------- #
def _day(d: date, method: str) -> Dict[str, Any]:
    return {"start": _iso(d), "end": _iso(d), "kind": "precise", "method": method}


def _interval(a: Optional[date], b: Optional[date], kind: str, method: str,
              kind_precise: bool = False) -> Dict[str, Any]:
    if a is None:
        return {"start": None, "end": None, "kind": kind, "method": method}
    if kind_precise and a == b:
        return {"start": _iso(a), "end": _iso(a), "kind": "evenement", "method": method}
    return {"start": _iso(a), "end": _iso(b or a), "kind": kind, "method": method}


def _back(J: date, n: int, unit: str) -> Dict[str, Any]:
    if unit in ("jour",):
        return _day(J - timedelta(days=n), "relative_doc")
    if unit in ("semaine",):
        return _day(J - timedelta(days=7 * n), "relative_doc")
    if unit in ("mois",):
        return _day(_add_months(J, -n), "relative_doc")
    return _day(_add_months(J, -12 * n), "relative_doc")  # an / annee


def _weekend(J: date) -> Dict[str, Any]:
    # nearest past weekend: Friday..Sunday of the most recent weekend before/at J
    back = (J.weekday() - 4) % 7          # days since last Friday
    fri = J - timedelta(days=back if back else 0)
    if J.weekday() < 4:                    # Mon-Thu -> previous weekend
        fri = J - timedelta(days=J.weekday() + 3)
    return _interval(fri, fri + timedelta(days=2), "intervalle", "relative_doc")


def _week_lun_ven(J: date) -> Dict[str, Any]:
    mon = J - timedelta(days=J.weekday())
    return _interval(mon, mon + timedelta(days=4), "intervalle", "relative_doc")


def _weekday_rel(J: date, wd: int, mode: str) -> Dict[str, Any]:
    if mode in ("passe", "dernier"):
        back = (J.weekday() - wd) % 7 or 7
        return _day(J - timedelta(days=back), "relative_doc")
    fwd = (wd - J.weekday()) % 7 or 7      # next occurrence strictly after J
    if mode == "sur-prochain":
        fwd += 7
    return _day(J + timedelta(days=fwd), "relative_doc")


def _recent_year(J: date, mo: int) -> int:
    return J.year if mo <= J.month else J.year - 1


def _whole_month(y: int, mo: int) -> Dict[str, Any]:
    return _interval(date(y, mo, 1), date(y, mo, _month_last(y, mo)), "flou", "relative_doc")


def _month_part(part: str, mo: int, y: int) -> Dict[str, Any]:
    spans = {"debut": (1, 10), "mi": (11, 20), "fin": (21, _month_last(y, mo)),
             "courant": (1, _month_last(y, mo))}
    a, b = spans.get(part, (1, _month_last(y, mo)))
    return _interval(date(y, mo, a), date(y, mo, b), "flou", "relative_doc")


def _rainy(low: str, J: Optional[date]) -> Dict[str, Any]:
    m = re.search(r"\b(\d{4})\b", low)
    y = int(m.group(1)) if m else (J.year if J else None)
    if y is None:
        return {"start": None, "end": None, "kind": "flou", "method": "event"}
    return _interval(date(y, *_RAINY_START), date(y, *_RAINY_END), "flou", "event")


def _num_val(tok):
    return int(tok) if str(tok).isdigit() else _NUMWORDS.get(tok, 1)


def _shift(d0, n, unit, sign):
    """Shift a date by n units in the given direction (sign -1 before / +1 after)."""
    if unit == "jour":
        return d0 + sign * timedelta(days=n)
    if unit == "semaine":
        return d0 + sign * timedelta(days=7 * n)
    if unit == "mois":
        return _add_months(d0, sign * n)
    return _add_months(d0, sign * 12 * n)   # an / annee


def _anchor_find(trail, mon, ev, J):
    """Earliest datable anchor in the trailing text: an absolute date or a known event.
    Returns (start, end, (date_start, date_end)) positions relative to trail, or None."""
    cands = []
    m = re.search(r"\d{1,2}/\d{1,2}/\d{4}", trail)
    if m:
        p = m.group(0).split("/")
        try:
            d = date(int(p[2]), int(p[1]), int(p[0]))
            cands.append((m.start(), m.end(), (d, d)))
        except ValueError:
            pass
    m = re.search(r"\d{1,2}\s+(?:" + mon + r")(?:\s+\d{4})?", trail)
    if m:
        dd = re.match(r"(\d{1,2})\s+(" + mon + r")(?:\s+(\d{4}))?", m.group(0))
        if dd:
            y = int(dd.group(3)) if dd.group(3) else (_recent_year(J, _MONTHS[dd.group(2)]) if J else None)
            if y:
                try:
                    d = date(y, _MONTHS[dd.group(2)], int(dd.group(1)))
                    cands.append((m.start(), m.end(), (d, d)))
                except ValueError:
                    pass
    for pat, s0, e0, kind in ev:
        if kind == "inondation":
            continue
        mm = re.search(pat, trail)
        if mm:
            a, b = _to_date(s0), _to_date(e0)
            if a:
                cands.append((mm.start(), mm.end(), (a, b or a)))
    if not cands:
        return None
    cands.sort(key=lambda c: c[0])
    return cands[0]
