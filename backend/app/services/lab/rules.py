"""Deterministic reference-range validation.

THIS module — never the LLM — assigns LOW / WITHIN / HIGH. Order of checks:
  1. value unreadable or OCR confidence too low        -> UNREADABLE
  2. unit not in the config's supported conversions    -> UNSUPPORTED_UNIT
  3. standardized value outside plausible bounds       -> UNREADABLE (likely extraction error)
  4. reference: printed range (preferred) -> config default (sex-specific if known)
     -> otherwise NO_REFERENCE
  5. an OCR-read range far from the default range        -> UNREADABLE (likely a lost decimal point)
  6. v < low -> LOW ; v > high -> HIGH ; else WITHIN
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.schemas.models import Flag, LabResult
from app.services.lab.parser import ParsedRow
from app.services.lab.units import normalize_unit

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


@lru_cache
def load_pipeline_config(name: str) -> dict:
    return json.loads((CONFIG_DIR / f"{name}.json").read_text(encoding="utf-8"))


def _r(x: float | None) -> float | None:
    return None if x is None else round(x, 2)


def _reference(p: ParsedRow, cfg: dict, sex: str | None, factor: float) \
        -> tuple[float | None, float | None, str, list[str]]:
    """The printed range if there is one, else the config default -> (low, high, source, notes)."""
    if p.ref_low is None and p.ref_high is None:
        by_sex = cfg.get("default_range_by_sex", {})
        default = by_sex.get(sex) or cfg.get("default_range")
        if not default:
            return None, None, "none", []
        lo, hi = default
        label = f" ({sex})" if sex in by_sex else ""
        return lo, hi, "config", [f"No range printed on the report; MediScan default adult range{label} used."]
    lo = p.ref_low * factor if p.ref_low is not None else None
    hi = p.ref_high * factor if p.ref_high is not None else None
    if lo is not None and hi is not None and lo > hi:
        return hi, lo, "report", ["Printed range bounds were reversed and have been reordered."]
    return lo, hi, "report", []


def _flag(value: float, lo: float | None, hi: float | None) -> Flag:
    if lo is not None and value < lo:
        return Flag.LOW
    if hi is not None and value > hi:
        return Flag.HIGH
    return Flag.WITHIN


def validate_row(p: ParsedRow, cfg: dict, sex: str | None, ocr_min_conf: float) -> LabResult:
    unit, conf = cfg["unit"], p.row.conf
    found = dict(key=p.key, name=cfg["name"], raw_name=p.raw_name, raw_value=p.raw_value, raw_unit=p.raw_unit,
                 page=p.row.page, bbox=p.row.bbox, ocr_confidence=conf if conf < 1.0 else None)

    def not_assessed(flag: Flag, note: str) -> LabResult:
        return LabResult(**found, flag=flag, notes=[note])

    if p.value is None:
        return not_assessed(Flag.UNREADABLE, "Test name found but its value could not be read.")
    if conf < ocr_min_conf:
        return not_assessed(Flag.UNREADABLE, f"OCR confidence {conf:.2f} is below {ocr_min_conf:.2f}; "
                                             "value not used. Please check the original report.")
    factor = cfg["conversions"].get(normalize_unit(p.raw_unit))
    if factor is None:
        return not_assessed(Flag.UNSUPPORTED_UNIT, (
            f"Unit '{p.raw_unit}' is not supported for {cfg['name']}; value was not compared." if p.raw_unit else
            f"No unit was found next to the value; it was not compared (expected {unit})."))

    value = p.value * factor
    found |= dict(value=_r(value), unit=unit)
    if factor != 1:
        found["conversion_note"] = f"Converted {p.raw_value} {p.raw_unit} -> {_r(value)} {unit} (x{factor:g})"
    low_limit, high_limit = cfg["plausible"]
    if not low_limit <= value <= high_limit:
        return not_assessed(Flag.UNREADABLE, f"Value {_r(value)} {unit} is outside plausible bounds [{low_limit}, "
                                             f"{high_limit}] — likely an extraction error; not flagged.")

    lo, hi, source, notes = _reference(p, cfg, sex, factor)
    if source == "none":
        return not_assessed(Flag.NO_REFERENCE, "No reference range available; value not flagged.")
    usual_high = cfg["default_range"][1] if "default_range" in cfg else hi
    if conf < 1.0 and hi is not None and not usual_high / 4 <= hi <= usual_high * 4:
        return not_assessed(Flag.UNREADABLE, f"The printed range was read as {_r(lo)}-{_r(hi)} {unit}, far from the "
                                             "usual range, so it is likely an OCR error; not flagged.")
    return LabResult(**found, reference_low=_r(lo), reference_high=_r(hi), reference_source=source,
                     flag=_flag(value, lo, hi), notes=notes)


def validate_all(parsed: list[ParsedRow], pipeline: str, sex: str | None, ocr_min_conf: float) -> list[LabResult]:
    config = load_pipeline_config(pipeline)
    tests = config["tests"]
    results = [validate_row(p, tests[p.key], sex, ocr_min_conf) for p in parsed]
    found = {r.key for r in results}
    for key, cfg in tests.items():
        if cfg.get("core") and key not in found:
            results.append(LabResult(key=key, name=cfg["name"], flag=Flag.MISSING,
                                     notes=["Expected test not found in the report. No value was assumed."]))
    order = list(tests)
    results.sort(key=lambda r: order.index(r.key))
    return results


def summarize(results: list[LabResult]) -> dict[str, int]:
    out = {f.value: 0 for f in Flag}
    for r in results:
        out[r.flag.value] += 1
    return out
