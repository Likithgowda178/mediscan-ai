"""Unit normalization + supported-only conversion.

Only conversions listed in a test's config are applied. Any other unit is reported
as UNSUPPORTED_UNIT and the value is not compared — we never guess a conversion.
"""

from __future__ import annotations

import re

_SUPERSCRIPTS = str.maketrans({"³": "3", "⁶": "6", "⁹": "9", "¹": "1", "²": "2"})


def normalize_unit(unit: str | None) -> str:
    if not unit:
        return ""
    u = unit.strip().lower()
    u = u.replace("μ", "u").replace("µ", "u").replace("×", "x")
    # "10³" -> "10^3"
    u = re.sub(r"10([³⁶⁹]|¹²)", lambda m: "10^" + m.group(1).translate(_SUPERSCRIPTS), u)
    u = u.translate(_SUPERSCRIPTS)
    u = re.sub(r"\s+", "", u)
    u = u.replace("10*", "10^").replace("10e", "10^")
    u = re.sub(r"^x(?=10\^)", "", u)            # x10^3/ul -> 10^3/ul
    u = re.sub(r"^e(\d+)", r"10^\1", u)          # parser placeholder E3/ul -> 10^3/ul
    u = u.replace("cu.mm", "cumm").replace("cumm.", "cumm").replace("c.mm", "cumm")
    u = u.replace("mm³", "mm3").replace("/µl", "/ul")
    u = u.replace("iu/l", "iu/l").replace("u/litre", "u/l").replace("iu/litre", "iu/l")
    u = u.rstrip(".")
    return u


def convert(value: float, unit_raw: str | None, conversions: dict[str, float]) -> tuple[float | None, str]:
    """Return (factor, normalized_unit). factor is None if the unit is unsupported."""
    norm = normalize_unit(unit_raw)
    factor = conversions.get(norm)
    return factor, norm
