"""Deterministic reference-range validation.

THIS module — never the LLM — assigns LOW / WITHIN / HIGH. Order of checks:
  1. value unreadable or OCR confidence too low        -> UNREADABLE
  2. unit not in the config's supported conversions    -> UNSUPPORTED_UNIT
  3. standardized value outside plausible bounds       -> UNREADABLE (likely extraction error)
  4. reference: printed range (preferred) -> config default (sex-specific if known)
     -> otherwise NO_REFERENCE
  5. v < low -> LOW ; v > high -> HIGH ; else WITHIN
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


def _r(x: float | None, nd: int = 2) -> float | None:
    return None if x is None else round(x, nd)


def validate_row(p: ParsedRow, cfg: dict, sex: str | None, ocr_min_conf: float) -> LabResult:
    base = dict(
        key=p.key,
        name=cfg["name"],
        raw_name=p.raw_name,
        raw_value=p.raw_value,
        raw_unit=p.raw_unit,
        page=p.row.page,
        bbox=p.row.bbox,
        ocr_confidence=p.row.conf if p.row.conf < 1.0 else None,
    )
    notes: list[str] = []

    if p.value is None:
        return LabResult(**base, flag=Flag.UNREADABLE,
                         notes=["Test name found but its value could not be read."])
    if p.row.conf < ocr_min_conf:
        return LabResult(**base, flag=Flag.UNREADABLE,
                         notes=[f"OCR confidence {p.row.conf:.2f} is below {ocr_min_conf:.2f}; "
                                "value not used. Please check the original report."])

    norm_unit = normalize_unit(p.raw_unit)
    factor = cfg["conversions"].get(norm_unit)
    if factor is None:
        msg = (f"Unit '{p.raw_unit}' is not supported for {cfg['name']}; value was not compared."
               if p.raw_unit else
               f"No unit was found next to the value; it was not compared (expected {cfg['unit']}).")
        return LabResult(**base, flag=Flag.UNSUPPORTED_UNIT, notes=[msg])

    value = p.value * factor
    conversion_note = None
    if factor != 1:
        conversion_note = f"Converted {p.raw_value} {p.raw_unit} -> {_r(value)} {cfg['unit']} (x{factor:g})"

    lo_b, hi_b = cfg.get("plausible", [None, None])
    if (lo_b is not None and value < lo_b) or (hi_b is not None and value > hi_b):
        return LabResult(**base, value=_r(value), unit=cfg["unit"], conversion_note=conversion_note,
                         flag=Flag.UNREADABLE,
                         notes=[f"Value {_r(value)} {cfg['unit']} is outside plausible bounds "
                                f"[{lo_b}, {hi_b}] — likely an extraction error; not flagged."])

    # Reference range: report first, then config default.
    if p.ref_low is not None or p.ref_high is not None:
        lo = p.ref_low * factor if p.ref_low is not None else None
        hi = p.ref_high * factor if p.ref_high is not None else None
        source = "report"
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
            notes.append("Printed range bounds were reversed and have been reordered.")
    else:
        by_sex = cfg.get("default_range_by_sex", {})
        rng = by_sex.get(sex) if sex in by_sex else cfg.get("default_range")
        if rng:
            lo, hi = rng
            source = "config"
            label = f" ({sex})" if sex in by_sex else ""
            notes.append(f"No range printed on the report; MediScan default adult range{label} used.")
        else:
            return LabResult(**base, value=_r(value), unit=cfg["unit"], conversion_note=conversion_note,
                             flag=Flag.NO_REFERENCE, reference_source="none",
                             notes=["No reference range available; value not flagged."])

    if lo is not None and value < lo:
        flag = Flag.LOW
    elif hi is not None and value > hi:
        flag = Flag.HIGH
    else:
        flag = Flag.WITHIN

    return LabResult(**base, value=_r(value), unit=cfg["unit"], reference_low=_r(lo),
                     reference_high=_r(hi), reference_source=source,
                     conversion_note=conversion_note, flag=flag, notes=notes)


def validate_all(parsed: list[ParsedRow], pipeline: str, sex: str | None, ocr_min_conf: float) -> list[LabResult]:
    config = load_pipeline_config(pipeline)
    tests = config["tests"]
    results = [validate_row(p, tests[p.key], sex, ocr_min_conf) for p in parsed]
    found = {r.key for r in results}
    for key, cfg in tests.items():
        if cfg.get("core") and key not in found:
            results.append(LabResult(key=key, name=cfg["name"], flag=Flag.MISSING,
                                     notes=["Expected test not found in the report. No value was assumed."]))
    order = list(tests.keys())
    results.sort(key=lambda r: order.index(r.key))
    return results


def summarize(results: list[LabResult]) -> dict[str, int]:
    out = {f.value: 0 for f in Flag}
    for r in results:
        out[r.flag.value] += 1
    return out
