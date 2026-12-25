"""Row parser: turn a text row into (test, value, unit, reference range).

Matching is driven by the pipeline config's alias lists (longest alias wins, with
word boundaries), so "MCHC" never matches "MCH" and "A/G Ratio" never matches
"Albumin". Nothing is invented: unparseable pieces come back as None.
"""

from __future__ import annotations

import re
from collections.abc import Container
from dataclasses import dataclass
from datetime import datetime

from app.services.lab.extraction import Row
from app.services.lab.units import normalize_unit, plain_powers

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+"
_NUMBER = re.compile(rf"(?<![A-Za-z])(?:{_NUM})")   # skips digits glued to letters ("E3", "A1c")
_RANGE = re.compile(
    rf"(?P<lo>{_NUM})\s*(?:-|–|—|to)\s*(?P<hi>{_NUM})"                          # a - b, a to b
    rf"|(?:<=?|≤|up\s*to|less\s+than|below)\s*(?P<max>{_NUM})"                  # < b, up to b
    rf"|(?:>=?|≥|more\s+than|greater\s+than|above)\s*(?P<min>{_NUM})", re.I)    # > a
_EXPONENT = re.compile(r"(?:x|×|\*)?\s*10\s*(?:\^|\*|e)?\s*(12|3|6|9)(?=/)", re.I)
# "WBC 02 5.4 x10E3/uL": a zero-padded footnote number printed between the name and the value.
_FOOTNOTE = re.compile(r"^\s*0\d\s+(?=\d[\d.,]*\s*[A-Za-z%µμ])")
_MARKER = re.compile(r"(?:h|hh|high|l|ll|low|n|normal|abnormal|borderline|critical)?\**|↑|↓", re.I)
_UNIT_TOKEN = re.compile(r"[a-zA-Zµμ%/]")

_DATE = r"(\d{1,2}[/\-. ](?:\d{1,2}|[A-Za-z]{3,9})[/\-., ]+\d{2,4}\b|\d{4}-\d{2}-\d{2})"
_DATE_LABELS = [re.compile(rf"{label}(?:(?!birth|dob)[^\d\n]){{0,25}}{_DATE}", re.I)
                for label in ("collect", "(?:report|regist|receiv|date)")]   # collection date is preferred
_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d-%m-%y", "%d-%b-%Y", "%d-%b-%y", "%d-%B-%Y",
                 "%m-%d-%Y", "%m-%d-%y")   # month-first is tried last: only when day-first is impossible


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


def _to_float(s: str | None) -> float | None:
    return float(s.replace(",", "")) if s else None


def build_alias_index(tests: dict) -> list[tuple[re.Pattern, str]]:
    aliases = sorted(((alias.lower(), key) for key, cfg in tests.items() for alias in cfg["aliases"]),
                     key=lambda a: len(a[0]), reverse=True)  # longest alias first
    return [(re.compile(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])"), key) for alias, key in aliases]


def match_test(text: str, alias_index) -> tuple[str, re.Match] | None:
    low = text.lower()
    first_num = re.search(r"\d", low)
    limit = first_num.start() if first_num else len(low)
    for pat, key in alias_index:
        m = pat.search(low)
        if m and m.start() < limit:  # the test name must appear before the first number on the row
            return key, m
    return None


def _find_unit(text: str, known_units: Container[str]) -> str | None:
    """A unit this test supports if there is one, else the first unit-like word (for the message)."""
    words = [w for w in (t.strip("()[],;") for t in text.split())
             if _UNIT_TOKEN.search(w) and not _MARKER.fullmatch(w)]
    known = next((w for w in words if normalize_unit(w) in known_units), None)
    unitless = "" in known_units  # a ratio needs no unit, so a trailing word is not mistaken for one
    return known or (words[0] if words and not unitless else None)


def parse_rest(rest: str, known_units: Container[str] = ()) \
        -> tuple[str | None, float | None, str | None, float | None, float | None]:
    """Parse the part of a row after the test name -> (raw_value, value, unit, lo, hi)."""
    s = re.sub(r"\s*/\s*", "/", plain_powers(rest.replace(":", " ")))
    s = _FOOTNOTE.sub("", _EXPONENT.sub(r" E\1", s))

    ranges = list(_RANGE.finditer(s))
    value = next((n for n in _NUMBER.finditer(s)
                  if not any(r.start() <= n.start() < r.end() for r in ranges)), None)
    if value is None and len(ranges) > 1 and ranges[0]["lo"] is None:
        value = _NUMBER.search(s, ranges.pop(0).start())   # "<0.1 mg/dL  0.0 - 0.3": below detection
    # The reference range is the first one after the value, so a second range on the row (for
    # example the one for an absolute count) is never used. If the only numbers on the row belong
    # to a range, the value stays missing: a range bound is never read as the result.
    ref = next((r for r in ranges if value and r.start() >= value.end()), ranges[-1] if ranges else None)
    lo = _to_float(ref["lo"] or ref["min"]) if ref else None
    hi = _to_float(ref["hi"] or ref["max"]) if ref else None
    if value is None:
        return None, None, None, lo, hi

    after = s[value.end():ref.start()] + " " + s[ref.end():] if ref and ref.start() >= value.end() \
        else s[value.end():]
    return value.group(), _to_float(value.group()), _find_unit(after, known_units), lo, hi


def parse_rows(rows: list[Row], tests: dict) -> list[ParsedRow]:
    idx = build_alias_index(tests)
    found: dict[str, ParsedRow] = {}
    for row in rows:
        hit = match_test(row.text, idx)
        if not hit:
            continue
        key, m = hit
        # keep the first row that actually has a value (headers/notes lack one)
        if key in found and found[key].value is not None:
            continue
        raw_value, value, unit, lo, hi = parse_rest(row.text[m.end():], tests[key]["conversions"])
        if key not in found or value is not None:
            found[key] = ParsedRow(key, row.text[m.start():m.end()], raw_value, value, unit, lo, hi, row)
    return list(found.values())


def find_report_date(text: str) -> str | None:
    """The collection date as printed, else the first other labelled date (never the date of birth)."""
    for pattern in _DATE_LABELS:
        if m := pattern.search(text):
            return m.group(1)
    return None


def parse_date(printed: str | None) -> str | None:
    """Printed date -> ISO date, or None if the format is not known."""
    s = re.sub(r"[/\-., ]+", "-", printed or "")
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None
