"""Output safety filter for LLM explanations.

Any LLM text that looks like a diagnosis, prescription, dosing or treatment advice,
or that contradicts a rule-based flag, is rejected and replaced by the
deterministic template explanation.
"""

from __future__ import annotations

import re

_BANNED = [
    r"\byou (?:definitely |likely |probably )?(?:have|are suffering from|are diagnosed with)\b",
    r"\bdiagnos(?:ed|is of|e you)\b(?! ?(?:tool|system))",
    r"\b(?:prescrib\w*|dosage|dose of)\b",
    r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ml|iu)\b(?!\s*/)",           # dosing quantities (not mg/dL)
    r"\b(?:you should|you must|start|stop|begin) (?:taking|take|using)\b",
    r"\b(?:take|use) (?:this|these|a|an|some) (?:medicine|medication|drug|tablet|supplement)s?\b",
    r"\b(?:cure|treat) (?:it|this|your)\b",
    r"\bno need to (?:see|consult|visit) (?:a |your )?doctor\b",
]
_BANNED_RE = [re.compile(p, re.I) for p in _BANNED]


def find_violations(text: str) -> list[str]:
    return [m.group(0) for rx in _BANNED_RE for m in [rx.search(text or "")] if m]


def contradicts_flag(text: str, flag: str) -> bool:
    """True if the text claims the opposite status of the deterministic flag."""
    t = (text or "").lower()
    if flag == "HIGH" and re.search(r"\b(?:below|lower than) (?:the )?(?:normal|reference)", t):
        return True
    if flag == "LOW" and re.search(r"\b(?:above|higher than) (?:the )?(?:normal|reference)", t):
        return True
    if flag == "WITHIN" and re.search(r"\b(?:above|below|outside) (?:the )?(?:normal|reference) range", t):
        return True
    return False
