"""Unit normalization: many printed spellings -> one canonical key.

Only conversions listed in a test's config are applied. Any other unit is reported
as UNSUPPORTED_UNIT and the value is not compared, so a conversion is never guessed.
"""

from __future__ import annotations

import re

_SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
_VOLUME = re.compile(r"cu\.?mm|c\.?mm|mm3|mcl")   # cumm, cmm, mm³ and mcL are all one microlitre


def plain_powers(text: str) -> str:
    """10³ -> 10^3, 10¹² -> 10^12."""
    return re.sub(r"10([⁰¹²³⁴⁵⁶⁷⁸⁹]+)", lambda m: "10^" + m.group(1).translate(_SUPERSCRIPTS), text)


def normalize_unit(unit: str | None) -> str:
    u = re.sub(r"\s+", "", plain_powers(unit or "").lower()).replace("³", "3")
    u = u.replace("μ", "u").replace("µ", "u").replace("×", "x").replace("litre", "l")
    u = re.sub(r"^(?:x?10[\^*e]|e)(?=\d)", "10^", u)   # x10^3, 10*3, 10e3 and E3 -> 10^3
    u = _VOLUME.sub("ul", u).rstrip(".")
    return re.sub(r"/[i1|]$", "/l", u)                 # "U/I": a capital I printed or read for l
