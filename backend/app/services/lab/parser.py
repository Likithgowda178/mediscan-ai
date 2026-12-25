"""Row parser: turn a text row into (test, value, unit, reference range).

Matching is driven by the pipeline config's alias lists (longest alias wins, with
word boundaries), so "MCHC" never matches "MCH" and "A/G Ratio" never matches
"Albumin". Nothing is invented: unparseable pieces come back as None.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.services.lab.extraction import Row

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+"
_RANGE_PATTERNS = [
    # a - b / a to b
    (re.compile(rf"(?P<lo>{_NUM})\s*(?:-|–|—|to)\s*(?P<hi>{_NUM})", re.I), "both"),
    # < b, up to b
    (re.compile(rf"(?:<=?|≤|up\s*to|upto|less\s+than|below)\s*(?P<hi>{_NUM})", re.I), "hi"),
    # > a
    (re.compile(rf"(?:>=?|≥|more\s+than|greater\s+than|above)\s*(?P<lo>{_NUM})", re.I), "lo"),
]
_EXPONENT = re.compile(r"(?:x|×|\*)?\s*10\s*(?:\^|\*|e)?\s*(12|3|6|9)(?=\s*/)", re.I)
_SUPER = re.compile(r"(?:x|×)?\s*10([³⁶⁹])")
_FLAG_WORDS = re.compile(r"^(?:h|l|high|low|\*+|↑|↓|abnormal|normal|n)$", re.I)
_UNIT_TOKEN = re.compile(r"[a-zA-Zµμ%/]")
_DATE = re.compile(
    r"(?:date|reported|collected|sample\s*date|report\s*date)\s*[:\-]?\s*"
    r"(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
    re.I,
)


@dataclass
class ParsedRow:
    key: str
    raw_name: str
    raw_value: str | None
    value: float | None
    raw_unit: str | None
    ref_low: float | None
    ref_high: float | None
    row: Row


def _to_float(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except (ValueError, AttributeError):
        return None


def build_alias_index(tests: dict) -> list[tuple[re.Pattern, str, str]]:
    idx = []
    for key, cfg in tests.items():
        for alias in cfg["aliases"]:
            pat = re.compile(r"(?<![a-z0-9])" + re.escape(alias.lower()) + r"(?![a-z0-9])")
            idx.append((pat, key, alias))
    idx.sort(key=lambda t: len(t[2]), reverse=True)  # longest alias first
    return idx


def match_test(text: str, alias_index) -> tuple[str, re.Match] | None:
    low = text.lower()
    first_num = re.search(r"\d", low)
    for pat, key, _alias in alias_index:
        m = pat.search(low)
        # the test name must appear before the first number on the row
        if m and (first_num is None or m.start() < first_num.start()):
            return key, m
    return None


def _protect_exponents(s: str) -> str:
    s = _SUPER.sub(lambda m: " E" + {"³": "3", "⁶": "6", "⁹": "9"}[m.group(1)], s)
    return _EXPONENT.sub(lambda m: " E" + m.group(1), s)


def parse_rest(rest: str) -> tuple[str | None, float | None, str | None, float | None, float | None]:
    """Parse the part of a row after the test name -> (raw_value, value, unit, lo, hi)."""
    s = _protect_exponents(rest.replace(":", " ").strip())

    # Reference range: take the last match (ranges are normally printed after the value).
    range_span, lo, hi = None, None, None
    best = None
    for pat, kind in _RANGE_PATTERNS:
        for m in pat.finditer(s):
            if best is None or m.start() > best[0].start():
                best = (m, kind)
    # If the only numbers on the row belong to the range, the value is missing —
    # we must never read the range's lower bound as the result.
    if best:
        m, kind = best
        range_span = m.span()
        lo = _to_float(m.group("lo")) if kind in ("both", "lo") else None
        hi = _to_float(m.group("hi")) if kind in ("both", "hi") else None

    # Value: first number not inside the range span.
    raw_value, value, value_end = None, None, 0
    for vm in re.finditer(_NUM, s):
        if range_span and range_span[0] <= vm.start() < range_span[1]:
            continue
        # skip digits glued to letters (e.g. E3 placeholders, "A1c")
        if vm.start() > 0 and s[vm.start() - 1].isalpha():
            continue
        raw_value, value, value_end = vm.group(0), _to_float(vm.group(0)), vm.end()
        break

    # Unit: tokens after the value, before the range; else tokens after the range.
    unit = None
    if raw_value is not None:
        seg_end = range_span[0] if range_span and range_span[0] >= value_end else len(s)
        candidates = s[value_end:seg_end].split()
        if not candidates and range_span:
            candidates = s[range_span[1]:].split()
        for tok in candidates:
            tok = tok.strip("()[],;")
            if tok and not _FLAG_WORDS.match(tok) and _UNIT_TOKEN.search(tok):
                unit = tok
                break
    return raw_value, value, unit, lo, hi


def parse_rows(rows: list[Row], tests: dict) -> list[ParsedRow]:
    idx = build_alias_index(tests)
    found: dict[str, ParsedRow] = {}
    for row in rows:
        hit = match_test(row.text, idx)
        if not hit:
            continue
        key, m = hit
        rest = row.text[m.end():]
        raw_value, value, unit, lo, hi = parse_rest(rest)
        parsed = ParsedRow(key, row.text[m.start():m.end()], raw_value, value, unit, lo, hi, row)
        prev = found.get(key)
        # keep the first row that actually has a value (headers/notes lack one)
        if prev is None or (prev.value is None and value is not None):
            found[key] = parsed
    return list(found.values())


def find_report_date(text: str) -> str | None:
    m = _DATE.search(text)
    return m.group(1) if m else None
