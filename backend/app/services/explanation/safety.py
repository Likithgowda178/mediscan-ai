"""Output safety filter for LLM explanations.

Any LLM text that looks like a diagnosis, prescription, dosing or treatment advice,
gives false reassurance, or contradicts a rule-based flag, is rejected and replaced
by the deterministic template explanation. Rejecting a harmless sentence only costs
the AI wording, so the filter prefers to reject when unsure.
"""

from __future__ import annotations

import re

_BANNED = [re.compile(p, re.I) for p in (
    # naming a disease, or saying the user has one
    r"\b(?:hepatitis|cirrhosis|jaundice|cancer|tumou?rs?|fibrosis|gallstones?|ana?emi[ac]|leuka?emia)\b",
    r"\b(?:liver|kidney|heart) (?:disease|failure|damage|injury)\b|\bliver (?:is|may be|could be) damaged\b",
    r"\bfatty liver disease\b|\bsuffer(?:s|ing)? from\b|\bdiagnos(?:ed|is of|e you)\b",
    # medicines, doses (but not mg/dL) and treatment
    r"\b(?:prescri\w*|dosage|dose of)\b|\b\d+(?:\.\d+)?\s*(?:mg|mcg|ml|iu)\b(?!\s*/)",
    r"\b(?:you should|you must|start|stop|begin) (?:taking|take|using)\b",
    r"\b(?:take|use|try|consider)\b[^.]{0,30}\b(?:medicines?|medications?|drugs?|tablets?|supplements?|herbs?)\b",
    r"\b(?:paracetamol|acetaminophen|ibuprofen|aspirin|antibiotics?|statins?|milk thistle)\b",
    r"\b(?:cure|treat) (?:it|this|your)\b",
    # false reassurance
    r"(?:\bno|\bnot|n't) need (?:to (?:see|consult|visit) )?(?:a |your |any )?doctor\b",
    r"\b(?:nothing|no need) to worry\b|\bdon't worry\b",
    r"\bno (?:\w+ ){0,2}(?:abnormalit(?:y|ies)|problems?|concerns?)\b|\bnothing (?:abnormal|unusual|wrong)\b",
)]

_STATUS_WORDS = {
    "HIGH": ("above", "high", "higher", "elevated", "raised", "increased"),
    "LOW": ("below", "low", "lower", "reduced", "decreased"),
    "WITHIN": ("within", "normal", "fine", "healthy"),
}
_STATUS_OF = {word: status for status, words in _STATUS_WORDS.items() for word in words}
# "is slightly above", "falls below", "have a normal": the first status word after the verb counts.
_CLAIM = re.compile(
    r"\b(?:is|are|was|were|looks?|appears?|seems?|falls?|sits?|stays?|remains?|have|has|shows?)\s+"
    rf"(?:(?!not\b)[^\s.;]+\s+){{0,3}}?({'|'.join(_STATUS_OF)})\b", re.I)
_ALL_NORMAL = re.compile(r"(?<!not )\b(?:all|every|everything)\b[^.]{0,60}\b(?:normal|within|fine|healthy)\b", re.I)


def find_violations(text: str) -> list[str]:
    return [m.group(0) for rx in _BANNED if (m := rx.search(text or ""))]


def claimed_statuses(text: str) -> set[str]:
    """The statuses (HIGH / LOW / WITHIN) that the text gives to a value."""
    return {_STATUS_OF[m.group(1).lower()] for m in _CLAIM.finditer(text or "")}


def contradicts_flag(text: str, flag: str) -> bool:
    """True if the text gives a value any status other than its rule-based flag."""
    return bool(claimed_statuses(text) - {flag})


def contradicts_summary(text: str, flags: set[str]) -> bool:
    """True if the summary says everything is normal although some value is not WITHIN."""
    return flags != {"WITHIN"} and bool(_ALL_NORMAL.search(text or ""))
