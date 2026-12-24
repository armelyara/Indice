"""
moira.py -- Moira, the fact-date resolver (chronologie des faits).

Turns a source text into dated facts: for each temporal mention, it computes the
date of the FACT (not the date of the document).

Resolution order, safest first (validated design):
  1. blacklist (figurative, e.g. "ne avant-hier") -> never dated
  2. absolute date / period ("14 avril 2025", "du 3 au 7 mars 2024") -> ignores J
     + relative to a datable anchor ("deux jours apres le 14 avril") (A5)
  3. known event ("le coup d'Etat de 99", "la Tabaski 2024") -> events table
  4. narrative: relative to the previous dated fact ("le lendemain", "trois jours plus tard")
  5. relative to the document ("ca fait deux semaines", "la semaine derniere") -> from J
  6. weak readings (bare weekday, month without year)
  7. vague/old ("il y a longtemps", "ca fait des mois") -> kind "ancien", no date
  8. nothing matches -> not dated; the sentence is flagged as unresolved for the lexicon

Every fact carries the exact rule that produced it, a confidence label
(haute | moyenne | basse) and flags (ambiguous_order, year_inferred, ocr_fixed...),
so an analyst can audit each date. Same input + same pack -> same output.

J (the reference date) is the speaker's "now". It is detected or, when it can't be,
asked to the analyst by the app layer -- this module just receives it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
import re
import unicodedata
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


@dataclass
class DatedFact:
    span: str                 # the sentence the fact was read from
    expression: str           # the raw temporal expression ("ca fait deux semaines")
    start: Optional[str]      # ISO date, or None (ancien/undetermined)
    end: Optional[str]        # ISO date; start==end means a single day
    kind: str                 # precise | intervalle | flou | ancien | evenement
    method: str               # absolute | event | relative_doc | anchor | narrative | ancien
    source: str = ""          # provenance (source id)
    rule: str = ""            # exact rule id, for the audit trail ("abs.dmy_numeric")
    confidence: str = ""      # haute | moyenne | basse (a label, never shown as a number)
    flags: List[str] = field(default_factory=list)   # why the confidence is lowered
    anchor: str = ""          # expression of the fact this one was computed from


# Grammar words stay in code; vocabulary that varies by region lives in the pack.
_MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
           "juillet": 7, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
           "decembre": 12}
_WEEKDAYS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4,
             "samedi": 5, "dimanche": 6}
_NUMWORDS = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
             "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12,
             "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16, "vingt": 20,
             "trente": 30}
# French number words used to rebuild spelled-out dates (ASR / dictation output)
_NUM_UNITS = {"zero": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5,
              "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12,
              "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16}
_NUM_TENS = {"vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50,
             "soixante": 60}
_RAINY_START, _RAINY_END = (5, 1), (10, 31)        # broad rainy-season window (M,D)
_YEAR_PARTS = {"debut": ("01-01", "03-31"), "mi": ("05-01", "08-31"),
               "fin": ("10-01", "12-31"), "courant": ("01-01", "12-31")}
_ORD = {"premier": 1, "1": 1, "deuxieme": 2, "second": 2, "2e": 2, "troisieme": 3, "3e": 3,
        "quatrieme": 4, "4e": 4}
_STOP = {"avait", "etait", "apres", "avant", "depuis", "pendant", "alors", "quand",
         "cette", "cettes", "leurs", "notre", "votre", "entre", "lieu", "chez"}

# confidence: base level per rule family, lowered one step per flag below
_LEVELS = ["basse", "moyenne", "haute"]
_BASE = {"abs": 2, "period": 2, "event": 2, "anchor": 2, "rel": 2, "narr": 1,
         "weak": 0, "rainy": 0, "textmatch": 0}
_DOWNGRADE = {"ambiguous_order", "two_digit_year", "ocr_fixed", "year_inferred",
              "month_first", "weekday_mismatch", "spelled_out"}


def pack_from_json(data):
    """Pure: turn a parsed temporal pack (JSON dict) into (lexicon, events).

    The app layer does the file I/O and passes the already-parsed data here (keeps the
    core free of I/O). Events become dicts (pattern, start, end, kind, name, dates,
    recurring); resolve() also accepts the older (pattern, start, end, kind) tuples."""
    data = data or {}
    lex = data.get("lexicon") or {}
    events = [_event_dict(e) for e in (data.get("events") or [])]
    return lex, events


def _event_dict(e) -> Dict[str, Any]:
    if isinstance(e, dict):
        return {"pattern": e.get("pattern", ""), "start": e.get("start"), "end": e.get("end"),
                "kind": e.get("kind", "evenement"), "name": e.get("name", ""),
                "dates": e.get("dates") or {}, "recurring": e.get("recurring")}
    pat, s0, e0, kind = (list(e) + [None, None, None, None])[:4]
    return {"pattern": pat or "", "start": s0, "end": e0, "kind": kind or "evenement",
            "name": "", "dates": {}, "recurring": None}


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


def _month_last(y: int, m: int) -> int:
    return [31, 29 if y % 4 == 0 and (y % 100 or y % 400 == 0) else 28, 31, 30, 31, 30,
            31, 31, 30, 31, 30, 31][m - 1]


def _add_months(d: date, delta: int) -> date:
    m = d.month - 1 + delta
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, _month_last(y, m)))


def _safe_date(y: int, m: int, d: int) -> Optional[date]:
    """date() that returns None for impossible days (OCR '31/02') instead of raising."""
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _sentences(text: str) -> List[str]:
    # a dot between digits is part of a date (14.04.2025), not a sentence end
    parts = re.split(r"(?:(?<!\d)\.|\.(?!\d)|[!?\n])+", text or "")
    return [s.strip() for s in parts if s.strip()]


# ---------------------------------------------------------------- normalization
# A normalized sentence keeps, for each character, the index of the original
# character it came from, so every fact quotes the exact original expression.

class _Norm:
    def __init__(self, sent: str):
        self.chars: List[Tuple[str, int, bool]] = []   # (char, original index, ocr-fixed)
        for i, ch in enumerate(sent):
            if ch in "\u2019\u2018\u02bc":
                ch = "'"
            elif ch in "\u00a0\u202f\u2009":
                ch = " "
            for c in _strip(ch):
                self.chars.append((c, i, False))

    @property
    def text(self) -> str:
        return "".join(c for c, _, _ in self.chars)

    def sub(self, pattern: str, fn: Callable[[re.Match], Optional[str]], fixed: bool = False):
        s = self.text
        out: List[Tuple[str, int, bool]] = []
        last = 0
        for m in re.finditer(pattern, s):
            rep = fn(m)
            out.extend(self.chars[last:m.start()])
            seg = self.chars[m.start():m.end()]
            if rep is None or not seg:
                out.extend(seg)
            elif len(rep) == len(seg):
                out.extend((c, seg[k][1], fixed or seg[k][2]) for k, c in enumerate(rep))
            else:
                a, b = seg[0][1], seg[-1][1]
                out.extend((c, a if k < len(rep) - 1 else b, fixed) for k, c in enumerate(rep))
            last = m.end()
        out.extend(self.chars[last:])
        self.chars = out

    def orig(self, sent: str, a: int, b: int) -> str:
        if a >= b or not self.chars:
            return ""
        return sent[self.chars[a][1]:self.chars[b - 1][1] + 1]

    def fixed_in(self, a: int, b: int) -> bool:
        return any(f for _, _, f in self.chars[a:b])


_MON_RE = "|".join(sorted(_MONTHS, key=len, reverse=True))
_NUMW = sorted(list(_NUM_UNITS) + list(_NUM_TENS) + ["cent", "cents", "mille", "et"],
               key=len, reverse=True)
_NUMSEQ = r"(?:" + "|".join(_NUMW) + r")(?:[ -](?:" + "|".join(_NUMW) + r"))*"


def _numwords_value(seq: str) -> Optional[int]:
    """Value of a spelled-out French number ("deux mille vingt-cinq" -> 2025)."""
    toks = [t for t in re.split(r"[ -]+", seq) if t and t != "et"]
    if not toks:
        return None
    total, cur, prev = 0, 0, None
    for t in toks:
        if t in _NUM_UNITS:
            cur += _NUM_UNITS[t]
        elif t in _NUM_TENS:
            if _NUM_TENS[t] == 20 and prev == "quatre":
                cur += 80 - 4              # quatre-vingt
            else:
                cur += _NUM_TENS[t]
        elif t in ("cent", "cents"):
            cur = (cur or 1) * 100
        elif t == "mille":
            total += (cur or 1) * 1000
            cur = 0
        else:
            return None
        prev = t
    return total + cur


def _edit1(a: str, b: str) -> bool:
    """True if a and b differ by at most one substitution, insertion or deletion."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    if len(a) > len(b):
        a, b = b, a
    return any(a == b[:k] + b[k + 1:] for k in range(len(b)))


def _normalize(sent: str) -> _Norm:
    n = _Norm(sent)
    # OCR: letters read for digits inside numeric tokens ("l4" -> 14, "2O25" -> 2025)
    def ocr_digits(m):
        t = m.group(0)
        if re.search(r"\d", t) and re.search(r"[lio]", t):
            return t.translate(str.maketrans("lio", "110"))
        return None
    n.sub(r"(?<![a-z0-9])[0-9lio]{2,8}(?![a-z0-9])", ocr_digits, fixed=True)
    # glued tokens ("14avril2025")
    n.sub(r"(\d)(" + _MON_RE + r")", lambda m: m.group(1) + " " + m.group(2))
    n.sub(r"(" + _MON_RE + r")(\d)", lambda m: m.group(1) + " " + m.group(2))
    # OCR'd month words in a date context ("14 avri1 2025")
    def fuzzy_month(m):
        w = m.group(2)
        if w in _MONTHS:
            return None
        cand = w.translate(str.maketrans("10", "lo"))
        if cand in _MONTHS:
            return m.group(1) + cand
        if len(cand) >= 5:
            hits = [mo for mo in _MONTHS if len(mo) >= 5 and _edit1(cand, mo)]
            if len(hits) == 1:
                return m.group(1) + hits[0]
        return None
    n.sub(r"(\b\d{1,2} )([a-z01]{4,10})\b", fuzzy_month, fixed=True)
    # "1er" / "1 er" -> "1"
    n.sub(r"\b1 ?er\b", lambda m: "1")
    # spelled-out day before a month, and spelled-out year after a month or "l'an"
    def spelled_day(m):
        v = 1 if m.group(1) == "premier" else _numwords_value(m.group(1))
        return (str(v) + " " + m.group(2)) if v and 1 <= v <= 31 else None
    n.sub(r"\b(premier|" + _NUMSEQ + r") (" + _MON_RE + r")\b", spelled_day, fixed=True)
    def spelled_year(m):
        v = _numwords_value(m.group(2))
        return (m.group(1) + str(v)) if v and 1900 <= v <= 2100 else None
    n.sub(r"\b((?:" + _MON_RE + r"|l'an) )(" + _NUMSEQ + r")\b", spelled_year, fixed=True)
    return n


# ---------------------------------------------------------------- fact builders
def _mk(a: Optional[date], b: Optional[date], kind: str, method: str, rule: str,
        flags: Sequence[str] = (), anchor: str = "") -> Dict[str, Any]:
    if a is None:
        return {"start": None, "end": None, "kind": kind, "method": method, "rule": rule,
                "flags": list(flags), "anchor": anchor}
    b = b or a
    if kind == "precise" and a != b:
        kind = "intervalle"
    return {"start": _iso(a), "end": _iso(b), "kind": kind, "method": method, "rule": rule,
            "flags": list(flags), "anchor": anchor}


def _day(d: date, method: str, rule: str = "", flags: Sequence[str] = (), anchor: str = ""):
    return _mk(d, d, "precise", method, rule, flags, anchor)


def _confidence(rule: str, flags: Sequence[str]) -> str:
    family = rule.split(".")[0] if rule else "abs"
    lvl = _BASE.get(family, 1)
    lvl -= sum(1 for f in flags if f in _DOWNGRADE)
    return _LEVELS[max(0, min(2, lvl))]


def _recent_year(J: date, mo: int, day: int = 1) -> int:
    return J.year if (mo, day) <= (J.month, J.day) else J.year - 1


def _year2(y: int, J: Optional[date]) -> int:
    pivot = (J.year % 100 + 1) if J else 69
    return 2000 + y if y <= pivot else 1900 + y


def _week(J: date, delta: int) -> Tuple[date, date]:
    mon = J - timedelta(days=J.weekday()) + timedelta(days=7 * delta)
    return mon, mon + timedelta(days=6)


def _month_span(y: int, mo: int) -> Tuple[date, date]:
    return date(y, mo, 1), date(y, mo, _month_last(y, mo))


def _back(J: date, n: int, unit: str, sign: int = -1) -> date:
    if unit == "jour":
        return J + sign * timedelta(days=n)
    if unit == "semaine":
        return J + sign * timedelta(days=7 * n)
    if unit == "mois":
        return _add_months(J, sign * n)
    return _add_months(J, sign * 12 * n)   # an / annee


def _weekend(J: date) -> Tuple[date, date]:
    # nearest past weekend: Friday..Sunday of the most recent weekend before/at J
    back = (J.weekday() - 4) % 7
    fri = J - timedelta(days=back)
    if J.weekday() < 4:
        fri = J - timedelta(days=J.weekday() + 3)
    return fri, fri + timedelta(days=2)


def _weekday_rel(J: date, wd: int, mode: str) -> date:
    if mode in ("passe", "dernier"):
        back = (J.weekday() - wd) % 7 or 7
        return J - timedelta(days=back)
    fwd = (wd - J.weekday()) % 7 or 7
    if mode == "sur-prochain":
        fwd += 7
    return J + timedelta(days=fwd)


def _month_part(part: str, y: int, mo: int) -> Tuple[date, date]:
    last = _month_last(y, mo)
    a, b = {"debut": (1, 10), "mi": (11, 20), "fin": (21, last), "courant": (1, last)}.get(part, (1, last))
    return date(y, mo, a), date(y, mo, b)


def _num_val(tok: str) -> int:
    return int(tok) if str(tok).isdigit() else _NUMWORDS.get(tok, 1)


def _span_days(n: int, unit: str, idioms: Dict[str, int], q: str) -> Tuple[int, str]:
    """'huit jours' / 'quinze jours' mean one / two weeks in French usage (pack idioms)."""
    key = "%s %ss" % (q, unit) if unit == "jour" else ""
    if key in idioms:
        return int(idioms[key]), "jour"
    return n, unit


# ---------------------------------------------------------------- main entry
def resolve(text: str, ref_date=None, lexicon: Optional[Dict[str, Any]] = None,
            events=None, source: str = "") -> Tuple[List[DatedFact], List[str]]:
    """Return (dated_facts, unresolved_snippets)."""
    lex = lexicon or {}
    evs = [_event_dict(e) for e in (events if events is not None else [])]
    J = _ref_day(ref_date)
    facts: List[DatedFact] = []
    unresolved: List[str] = []

    rel_day = {_strip(k): v for k, v in (lex.get("relative_day") or {}).items()}
    rel_keys = sorted(rel_day, key=len, reverse=True)
    narrative = {_strip(k): v for k, v in (lex.get("narrative") or {}).items()}
    narr_keys = sorted(narrative, key=len, reverse=True)
    rel_period = lex.get("relative_period") or {}
    ago = sorted([_strip(x) for x in (lex.get("ago_markers") or [])], key=len, reverse=True)
    idioms = {_strip(k): v for k, v in (lex.get("idioms") or {}).items()}
    year_parts = lex.get("year_parts") or _YEAR_PARTS

    mon = _MON_RE
    wd = "|".join(_WEEKDAYS)
    num = r"(\d+|" + "|".join(sorted(_NUMWORDS, key=len, reverse=True)) + r")"
    unit_re = r"(jour|semaine|mois|an|annee)s?"
    art = r"(?:du |de la |de l'|de |des |d')"

    last_fact: Optional[DatedFact] = None          # narrative reference time
    memory: Dict[str, DatedFact] = {}              # content word -> fact, for "apres la reunion"

    for sent in _sentences(text):
        nz = _normalize(sent)
        low = nz.text
        cand: List[Tuple[int, int, int, Callable[[], Optional[Dict[str, Any]]]]] = []
        late: List[Tuple[int, int, Callable[[Optional[DatedFact]], Optional[Dict[str, Any]]]]] = []
        invalid = False

        suppressed: List[Tuple[int, int]] = []
        for pat in lex.get("blacklist", []):
            for m in re.finditer(pat, low):
                suppressed.append((m.start(), m.end()))

        def free(a: int, b: int) -> bool:
            return not any(a < se and ss < b for ss, se in suppressed)

        def add(pri, a, b, build):
            cand.append((pri, a, b, build))

        def add_m(pri, m, build):
            cand.append((pri, m.start(), m.end(), build))

        # ---- 1. absolute dates and periods (P1)
        def dmy_numeric(a, b, yy):
            fl = []
            y = int(yy)
            if len(yy) == 2:
                y = _year2(y, J)
                fl.append("two_digit_year")
            d, mo = a, b
            if b > 12 and a <= 12:
                d, mo = b, a
                fl.append("month_first")
            elif a <= 12 and b <= 12 and a != b:
                fl.append("ambiguous_order")
            return _safe_date(y, mo, d), fl

        for m in re.finditer(r"\b(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})\b", low):
            dd, fl = dmy_numeric(int(m.group(1)), int(m.group(3)), m.group(4))
            if dd is None:
                invalid = True
                continue
            add_m(1, m, lambda dd=dd, fl=fl: _day(dd, "absolute", "abs.dmy_numeric", fl))
        for m in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", low):
            dd = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if dd is None:
                invalid = True
                continue
            add_m(1, m, lambda dd=dd: _day(dd, "absolute", "abs.iso"))
        for m in re.finditer(r"\b(\d{1,2}) (" + mon + r")(?: (\d{4}))?\b", low):
            d, mo = int(m.group(1)), _MONTHS[m.group(2)]
            if m.group(3):
                dd = _safe_date(int(m.group(3)), mo, d)
                if dd is None:
                    invalid = True
                    continue
                add_m(1, m, lambda dd=dd: _day(dd, "absolute", "abs.dmy_text"))
            elif J is not None:
                dd = _safe_date(_recent_year(J, mo, d), mo, d)
                if dd is not None:
                    add_m(1, m, lambda dd=dd: _day(dd, "absolute", "abs.dm_text", ["year_inferred"]))
        if J is not None:
            for m in re.finditer(r"\b(?:le|du|au) (\d{1,2})/(\d{1,2})\b(?![/.-]\d)", low):
                a, b = int(m.group(1)), int(m.group(2))
                fl = ["year_inferred"] + (["ambiguous_order"] if a <= 12 and b <= 12 and a != b else [])
                if b > 12 and a <= 12:
                    a, b = b, a
                    fl.append("month_first")
                if not 1 <= b <= 12:
                    continue
                dd = _safe_date(_recent_year(J, b, a), b, a)
                if dd is not None:
                    add(1, m.start(1), m.end(), lambda dd=dd, fl=fl: _day(dd, "absolute", "abs.dm_numeric", fl))
        for m in re.finditer(r"\b(" + mon + r") (\d{4})\b", low):
            mo, y = _MONTHS[m.group(1)], int(m.group(2))
            add_m(1, m, lambda mo=mo, y=y: _mk(*_month_span(y, mo), "flou", "absolute", "abs.month_year"))
        for m in re.finditer(r"\b(?:en|depuis|l'an|annee) (\d{4})\b", low):
            y = int(m.group(1))
            if 1900 <= y <= 2100:
                add(1, m.start(1) if not low[m.start():].startswith("l'an") else m.start(), m.end(),
                    lambda y=y: _mk(date(y, 1, 1), date(y, 12, 31), "flou", "absolute", "abs.year"))
        # periods
        for m in re.finditer(r"\bdu (\d{1,2})(?: (" + mon + r"))? au (\d{1,2}) (" + mon + r")(?: (\d{4}))?\b", low):
            mo2 = _MONTHS[m.group(4)]
            mo1 = _MONTHS[m.group(2)] if m.group(2) else mo2
            fl = []
            if m.group(5):
                y = int(m.group(5))
            elif J is not None:
                y = _recent_year(J, mo2, int(m.group(3)))
                fl.append("year_inferred")
            else:
                continue
            y1 = y - 1 if mo1 > mo2 else y
            a, b = _safe_date(y1, mo1, int(m.group(1))), _safe_date(y, mo2, int(m.group(3)))
            if a and b and a <= b:
                add_m(1, m, lambda a=a, b=b, fl=fl: _mk(a, b, "intervalle", "absolute", "period.du_au", fl))
        for m in re.finditer(r"\bentre (" + mon + r") et (" + mon + r") (\d{4})\b", low):
            y, m1, m2 = int(m.group(3)), _MONTHS[m.group(1)], _MONTHS[m.group(2)]
            if m1 <= m2:
                add_m(1, m, lambda y=y, m1=m1, m2=m2: _mk(_month_span(y, m1)[0], _month_span(y, m2)[1],
                                                           "intervalle", "absolute", "period.entre_mois"))
        for m in re.finditer(r"\b(?:de|entre) (\d{4}) (?:a|et) (\d{4})\b", low):
            y1, y2 = int(m.group(1)), int(m.group(2))
            if 1900 <= y1 <= y2 <= 2100:
                add_m(1, m, lambda y1=y1, y2=y2: _mk(date(y1, 1, 1), date(y2, 12, 31), "intervalle",
                                                       "absolute", "period.annees"))
        for m in re.finditer(r"\b(debut|mi|fin|courant)[ -](\d{4})\b", low):
            y = int(m.group(2))
            s0, e0 = year_parts.get(m.group(1), ("01-01", "12-31"))
            add_m(1, m, lambda y=y, s0=s0, e0=e0: _mk(_to_date("%d-%s" % (y, s0)), _to_date("%d-%s" % (y, e0)),
                                                       "flou", "absolute", "period.partie_annee"))
        for m in re.finditer(r"\b(premier|1|deuxieme|second|2e|troisieme|3e|quatrieme|4e) (trimestre|semestre) (\d{4})\b", low):
            k, y = _ORD[m.group(1)], int(m.group(3))
            size = 3 if m.group(2) == "trimestre" else 6
            if k * size <= 12:
                a = date(y, (k - 1) * size + 1, 1)
                b = date(y, k * size, _month_last(y, k * size))
                add_m(1, m, lambda a=a, b=b: _mk(a, b, "intervalle", "absolute", "period.trimestre"))
        if J is not None:
            for m in re.finditer(r"\bdepuis (?:le )?(\d{1,2}) (" + mon + r") (\d{4})\b", low):
                a = _safe_date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1)))
                if a and a <= J:
                    add_m(1, m, lambda a=a: _mk(a, J, "intervalle", "absolute", "period.depuis", ["open_end"]))

        # ---- A5. relative to a datable anchor (P1), else to a fact named earlier (late)
        for m in re.finditer(r"\b" + num + r"\s+" + unit_re + r"\s+(avant|apres)\s+(?:le |la |l'|les |du )?", low):
            n, unit, sign = _num_val(m.group(1)), m.group(2), (-1 if m.group(3) == "avant" else 1)
            anc = _anchor_find(low[m.end():m.end() + 60], evs, J)
            if anc:
                rs, re_, (ad, bd), aexpr = anc
                d = _back(ad if sign < 0 else bd, n, unit, sign)
                add(1, m.start(), m.end() + re_,
                    lambda d=d, ax=low[m.end() + rs:m.end() + re_]: _day(d, "anchor", "anchor.absolute", anchor=ax))
            else:
                head = re.match(r"([a-z]{4,})", low[m.end():])
                if head:
                    late.append((m.start(), m.end() + head.end(),
                                 lambda ref, n=n, unit=unit, sign=sign, w=head.group(1):
                                 _from_memory(memory, w, n, unit, sign)))
        for m in re.finditer(r"\b(la veille|a la veille|le lendemain|au lendemain|le surlendemain|au surlendemain)\s+" + art, low):
            anc = _anchor_find(low[m.end():m.end() + 60], evs, J)
            off = -1 if "veille" in m.group(1) else (2 if "surlendemain" in m.group(1) else 1)
            if anc:
                rs, re_, (ad, bd), aexpr = anc
                d = ad + timedelta(days=off) if off < 0 else bd + timedelta(days=off)
                add(1, m.start(), m.end() + re_,
                    lambda d=d, ax=low[m.end() + rs:m.end() + re_]: _day(d, "anchor", "anchor.absolute", anchor=ax))
            else:
                head = re.match(r"([a-z]{4,})", low[m.end():])
                if head:
                    late.append((m.start(), m.end() + head.end(),
                                 lambda ref, off=off, w=head.group(1):
                                 _from_memory(memory, w, abs(off), "jour", -1 if off < 0 else 1)))

        # ---- 2. known events (P2)
        for e in evs:
            if not e["pattern"]:
                continue
            for m in re.finditer(e["pattern"], low):
                built = _event_fact(e, low, m, J)
                if built is not None:
                    add_m(2, m, lambda built=built: built)

        # ---- 6/7. vague/old
        for pat in lex.get("ancien", []):
            for m in re.finditer(pat, low):
                add_m(7, m, lambda: _mk(None, None, "ancien", "ancien", "rel.ancien"))

        # ---- narrative (late): needs the previous dated fact, never J
        for k in narr_keys:
            for m in re.finditer(r"(?<![a-z'])" + re.escape(k) + r"(?![a-z])(?!\s+" + art + r")", low):
                late.append((m.start(), m.end(), lambda ref, off=narrative[k]:
                             _day(_ref_start(ref) + timedelta(days=off), "narrative", "narr.mot", anchor=ref.expression)
                             if ref else None))
        for m in re.finditer(r"\b" + num + r"\s+" + unit_re + r"\s+(plus tard|plus tot|auparavant|apres|avant)\b(?!\s+(?:le|la|l'|les|du|de|des|d')\b)", low):
            n, unit = _num_val(m.group(1)), m.group(2)
            sign = 1 if m.group(3) in ("plus tard", "apres") else -1
            late.append((m.start(), m.end(), lambda ref, n=n, unit=unit, sign=sign:
                         _day(_back(_ref_start(ref) if sign > 0 else _ref_start(ref), n, unit, sign),
                              "narrative", "narr.decalage", anchor=ref.expression) if ref else None))

        if J is not None:
            # ---- 3. relative amount: "il y a / ca fait / ya N unit", "dans N unit"
            markers = ago or ["il y a", "ca fait"]
            mk = "|".join(re.escape(x) for x in markers)
            for m in re.finditer(r"(?<![a-z])(?:" + mk + r")\s+" + num + r"\s+" + unit_re + r"\b", low):
                q, unit = m.group(1), m.group(2)
                n, unit2 = _span_days(_num_val(q), unit, idioms, q)
                add_m(3, m, lambda n=n, u=unit2: _day(_back(J, n, u), "relative_doc", "rel.il_y_a"))
            for m in re.finditer(r"\bdans\s+" + num + r"\s+" + unit_re + r"\b", low):
                q, unit = m.group(1), m.group(2)
                n, unit2 = _span_days(_num_val(q), unit, idioms, q)
                add_m(3, m, lambda n=n, u=unit2: _day(_back(J, n, u, 1), "relative_doc", "rel.dans"))

            # ---- 4. relative day words (word-bounded: "cahier" is not "hier")
            for k in rel_keys:
                for m in re.finditer(r"(?<![a-z'])" + re.escape(k) + r"(?![a-z]|-la\b)", low):
                    add_m(4, m, lambda off=rel_day[k]: _day(J + timedelta(days=off), "relative_doc", "rel.mot"))
            for pat, spec in rel_period.items():
                unit, delta = spec[0], int(spec[1])
                for m in re.finditer(pat, low):
                    add_m(4, m, lambda unit=unit, delta=delta: _rel_period(J, unit, delta))
            for m in re.finditer(r"\ble (\d{1,2}) (?:du mois )?(dernier|passe|prochain)\b|\ble (\d{1,2}) de ce mois\b", low):
                d = int(m.group(1) or m.group(3))
                delta = {"dernier": -1, "passe": -1, "prochain": 1}.get(m.group(2) or "", 0)
                base = _add_months(J.replace(day=1), delta)
                dd = _safe_date(base.year, base.month, d)
                if dd:
                    add_m(3, m, lambda dd=dd: _day(dd, "relative_doc", "rel.jour_du_mois"))
            for m in re.finditer(r"\b(debut|mi|fin|courant)(?: du)? mois(?: (dernier|passe|prochain))?\b", low):
                delta = {"dernier": -1, "passe": -1, "prochain": 1}.get(m.group(2) or "", 0)
                base = _add_months(J.replace(day=1), delta)
                add_m(3, m, lambda p=m.group(1), b=base: _mk(*_month_part(p, b.year, b.month), "flou",
                                                             "relative_doc", "rel.partie_mois"))
            for pat in lex.get("weekend", []):
                for m in re.finditer(pat, low):
                    add_m(4, m, lambda: _mk(*_weekend(J), "intervalle", "relative_doc", "rel.weekend"))
            for pat in lex.get("ensemaine", []):
                for m in re.finditer(pat, low):
                    add_m(4, m, lambda: _mk(*_week(J, 0)[:1], _week(J, 0)[0] + timedelta(days=4),
                                            "intervalle", "relative_doc", "rel.en_semaine"))
            for m in re.finditer(r"\b(" + wd + r")\s+(sur-prochain|prochain|passe|dernier)\b", low):
                add_m(4, m, lambda m=m: _day(_weekday_rel(J, _WEEKDAYS[m.group(1)], m.group(2)),
                                             "relative_doc", "rel.jour_semaine"))
            # ---- 5/6. weak readings
            for m in re.finditer(r"\b(" + wd + r")\b(?!\s+(?:sur-prochain|prochain|passe|dernier|\d))", low):
                add_m(5, m, lambda m=m: _day(_weekday_rel(J, _WEEKDAYS[m.group(1)], "passe"),
                                             "relative_doc", "weak.jour_seul", ["assumed_past"]))
            for m in re.finditer(r"\b(debut|mi|fin|courant)[ -]?(" + mon + r")(?:\s+(\d{4}))?\b", low):
                mo = _MONTHS[m.group(2)]
                y = int(m.group(3)) if m.group(3) else _recent_year(J, mo)
                fl = [] if m.group(3) else ["year_inferred"]
                add_m(5, m, lambda p=m.group(1), y=y, mo=mo, fl=fl: _mk(*_month_part(p, y, mo), "flou",
                                                                        "relative_doc", "rel.partie_mois", fl))
            for m in re.finditer(r"\ben\s+(" + mon + r")\b(?!\s+\d{4})", low):
                mo = _MONTHS[m.group(1)]
                add_m(6, m, lambda mo=mo: _mk(*_month_span(_recent_year(J, mo), mo), "flou",
                                              "relative_doc", "rel.mois_seul", ["year_inferred"]))
            for m in re.finditer(r"l'?an(?:nee)? (?:dernier|derniere|passee|passe)", low):
                add_m(6, m, lambda: _mk(date(J.year - 1, 1, 1), date(J.year - 1, 12, 31), "flou",
                                        "relative_doc", "rel.an_dernier"))

        # ---- arbitration: safest first, then position, then longest
        chosen: List[Tuple[int, int, DatedFact]] = []

        def overlaps(a, b):
            return any(a < te and ts < b for ts, te, _ in chosen)

        def emit(a, b, d):
            fl = list(d.get("flags") or [])
            if nz.fixed_in(a, b):
                fl.append("ocr_fixed")
            f = DatedFact(span=sent, expression=nz.orig(sent, a, b), start=d["start"], end=d["end"],
                          kind=d["kind"], method=d["method"], source=source, rule=d.get("rule", ""),
                          confidence="", flags=fl, anchor=d.get("anchor", ""))
            f.confidence = _confidence(f.rule, f.flags)
            chosen.append((a, b, f))

        for pri, a, b, build in sorted(cand, key=lambda c: (c[0], c[1], -(c[2] - c[1]))):
            if not free(a, b) or overlaps(a, b):
                continue
            d = build()
            if d is None:
                continue
            # an event immediately refined by an explicit date ("les inondations de juin 2018")
            if d["method"] == "event" and any(ts >= b and re.fullmatch(r"\s*(?:de|du|d'|en|,)?\s*", low[b:ts])
                                               and f.method == "absolute" for ts, te, f in chosen):
                continue
            emit(a, b, d)

        # narrative / named-anchor facts, left to right, each from the latest fact before it
        for a, b, build in sorted(late, key=lambda c: (c[0], -(c[1] - c[0]))):
            if not free(a, b) or overlaps(a, b):
                continue
            before = [f for ts, te, f in chosen if ts < a and f.start]
            ref = max(before, key=lambda f: f.span.find(f.expression)) if before else last_fact
            d = build(ref)
            if d is None:
                continue
            emit(a, b, d)

        chosen.sort(key=lambda c: c[0])
        # a weekday glued to an explicit date is checked, not read as a second fact
        for m in re.finditer(r"\b(" + wd + r") (\d{1,2})\b", low):
            for ts, te, f in chosen:
                if ts == m.start(2) and f.start and f.kind == "precise":
                    if date.fromisoformat(f.start).weekday() != _WEEKDAYS[m.group(1)]:
                        f.flags.append("weekday_mismatch")
                        f.confidence = _confidence(f.rule, f.flags)
        for a, b, f in chosen:
            facts.append(f)
            if f.start:
                last_fact = f
                for w in re.findall(r"[a-z]{5,}", _strip(f.span)):
                    if w not in _STOP and w not in _MONTHS:
                        memory[w] = f

        # unresolved heuristic: a year / month / weekday token that produced nothing
        if invalid:
            unresolved.append(sent)
            continue
        for m in re.finditer(r"\b(\d{4}|" + mon + r"|" + wd + r")\b", low):
            if free(m.start(), m.end()) and not any(ts <= m.start() < te for ts, te, _ in chosen):
                unresolved.append(sent)
                break

    return facts, unresolved


def needs_reference(text: str, lexicon: Optional[Dict[str, Any]] = None) -> bool:
    """True if the text carries date expressions that only J can resolve (relative to
    the document). Drives the app's 'detect, else ask J' flow."""
    lex = lexicon or {}
    low = _strip(text or "")
    num = r"(?:\d+|" + "|".join(_NUMWORDS) + r")"
    markers = [re.escape(_strip(x)) for x in (lex.get("ago_markers") or ["il y a", "ca fait"])]
    pats = [r"(?<![a-z'])" + re.escape(_strip(k)) + r"(?![a-z])" for k in lex.get("relative_day", {})]
    pats += lex.get("weekend", []) + lex.get("ensemaine", []) + list((lex.get("relative_period") or {}).keys())
    pats += [r"(?:" + "|".join(markers) + r")\s+" + num + r"\s+(?:jour|semaine|mois|an|annee)s?",
             r"\bdans\s+" + num + r"\s+(?:jour|semaine|mois|an|annee)s?",
             r"\b(?:" + "|".join(_WEEKDAYS) + r")\b",
             r"\b\d{1,2} (?:" + _MON_RE + r")\b(?! \d{4})",
             r"l'?an(?:nee)? (?:dernier|derniere|passee|passe)"]
    return any(re.search(pp, low) for pp in pats)


# ---------------------------------------------------------------- helpers
def _ref_start(ref: "DatedFact") -> date:
    return date.fromisoformat(ref.end if ref.end else ref.start)


def _rel_period(J: date, unit: str, delta: int) -> Dict[str, Any]:
    if unit == "week":
        a, b = _week(J, delta)
    elif unit == "month":
        base = _add_months(J.replace(day=1), delta)
        a, b = _month_span(base.year, base.month)
    else:
        a, b = date(J.year + delta, 1, 1), date(J.year + delta, 12, 31)
    return _mk(a, b, "flou", "relative_doc", "rel.periode")


def _from_memory(memory: Dict[str, DatedFact], word: str, n: int, unit: str, sign: int):
    """'deux jours apres la reunion' when 'la reunion' was dated earlier in the source."""
    f = memory.get(word)
    if f is None or not f.start:
        return None
    base = date.fromisoformat(f.start if sign < 0 else f.end)
    return _day(_back(base, n, unit, sign), "anchor", "textmatch.fait_nomme", anchor=f.expression)


def _event_year(low: str, m: re.Match) -> Optional[int]:
    inside = re.search(r"\b(1[89]\d\d|20\d\d|99)\b", low[m.start():m.end()])
    after = re.match(r"\W{0,3}(?:de |du |d'|en |)(\d{4})\b", low[m.end():m.end() + 12])
    if after:
        return int(after.group(1))
    if inside:
        v = int(inside.group(1))
        return 1999 if v == 99 else v
    return None


def _event_fact(e: Dict[str, Any], low: str, m: re.Match, J: Optional[date]) -> Optional[Dict[str, Any]]:
    rule = "event." + (e.get("name") or "table")
    y = _event_year(low, m)
    tail = low[m.end():m.end() + 15]
    if e["kind"] == "inondation":
        fl = []
        if y is None and J is not None:
            y, fl = J.year, ["year_inferred"]
        if y is None:
            return None
        return _mk(date(y, *_RAINY_START), date(y, *_RAINY_END), "flou", "event", "rainy." + (e.get("name") or "saison_pluies"), fl)
    if e.get("dates"):
        table = {int(k): v for k, v in e["dates"].items()}
        fl = []
        if y is None:
            if J is None:
                return None
            past = [k for k, v in table.items() if _to_date(v[0]) and _to_date(v[0]) <= J]
            if not past:
                return None
            y, fl = max(past), ["year_inferred"]
        if y not in table:
            return None
        s0, e0 = table[y]
        return _mk(_to_date(s0), _to_date(e0), "evenement", "event", rule, fl)
    if e.get("recurring"):
        rec = e["recurring"]
        s_md, e_md = (rec, rec) if isinstance(rec, str) else (rec[0], rec[1])
        fl = []
        if y is None:
            if J is None:
                return None
            strict = bool(re.match(r"\s*(?:dernier|derniere|passe|passee)\b", tail))
            y = J.year
            if _to_date("%d-%s" % (y, s_md)) > J or (strict and _to_date("%d-%s" % (y, s_md)) == J):
                y -= 1
            fl = ["year_inferred"]
        return _mk(_to_date("%d-%s" % (y, s_md)), _to_date("%d-%s" % (y, e_md)), "evenement", "event", rule, fl)
    a, b = _to_date(e.get("start")), _to_date(e.get("end"))
    if a is None:
        return None
    # an explicit year right after the mention that the event does not cover -> another event
    near = re.findall(r"\b(1[89]\d\d|20\d\d)\b", low[m.end():m.end() + 25])
    if near and not any(a.year <= int(x) <= (b or a).year for x in near):
        return None
    return _mk(a, b or a, "evenement", "event", rule)


def _anchor_find(trail: str, evs: List[Dict[str, Any]], J: Optional[date]):
    """Earliest datable anchor in the trailing text: an absolute date or a known event.
    Returns (start, end, (date_start, date_end), expression) relative to trail, or None."""
    cands = []
    m = re.search(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{4}", trail)
    if m:
        p = re.split(r"[/.-]", m.group(0))
        d = _safe_date(int(p[2]), int(p[1]), int(p[0]))
        if d:
            cands.append((m.start(), m.end(), (d, d)))
    m = re.search(r"\d{1,2} (?:" + _MON_RE + r")(?: \d{4})?", trail)
    if m:
        dd = re.match(r"(\d{1,2}) (" + _MON_RE + r")(?: (\d{4}))?", m.group(0))
        mo = _MONTHS[dd.group(2)]
        y = int(dd.group(3)) if dd.group(3) else (_recent_year(J, mo, int(dd.group(1))) if J else None)
        d = _safe_date(y, mo, int(dd.group(1))) if y else None
        if d:
            cands.append((m.start(), m.end(), (d, d)))
    for e in evs:
        if e["kind"] == "inondation" or not e["pattern"]:
            continue
        mm = re.search(e["pattern"], trail)
        if mm:
            f = _event_fact(e, trail, mm, J)
            if f and f["start"]:
                cands.append((mm.start(), mm.end(), (_to_date(f["start"]), _to_date(f["end"]))))
    if not cands:
        return None
    cands.sort(key=lambda c: c[0])
    s, e_, dd = cands[0]
    return s, e_, dd, trail[s:e_]
