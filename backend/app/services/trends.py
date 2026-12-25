"""Biomarker trends across a user's history (descriptive only, never diagnostic)."""

from __future__ import annotations

from app.schemas.models import Flag
from app.services.lab.parser import parse_date

VALID = {Flag.LOW.value, Flag.WITHIN.value, Flag.HIGH.value}


def available_markers(analyses: list[dict]) -> list[dict]:
    """Values that can be followed over time. `analyses` comes newest first."""
    seen: dict[str, dict] = {}
    for a in analyses:
        lab = a.get("lab")
        if not lab:
            continue
        for r in lab["results"]:
            if r["flag"] in VALID:
                m = seen.setdefault(r["key"], {"key": r["key"], "name": r["name"], "count": 0,
                                               "category": a["category"], "latest_flag": r["flag"]})
                m["count"] += 1
    return sorted(seen.values(), key=lambda m: (-m["count"], m["name"]))


def marker_trend(analyses: list[dict], key: str) -> dict:
    points = []
    for a in analyses:
        lab = a.get("lab")
        if not lab:
            continue
        for r in lab["results"]:
            if r["key"] == key and r["flag"] in VALID:
                printed = parse_date(lab.get("report_date"))
                points.append({"analysis_id": a["id"], "date": printed or a["created_at"][:10],
                               "date_source": "report" if printed else "upload", "value": r["value"], "unit": r["unit"],
                               "flag": r["flag"], "reference_low": r.get("reference_low"),
                               "reference_high": r.get("reference_high"), "name": r["name"]})
    points.sort(key=lambda p: p["date"])
    direction = "insufficient_data"
    if len(points) >= 2:
        first, last = points[0]["value"], points[-1]["value"]
        change = (last - first) / abs(first) if first else 0.0
        direction = "stable" if abs(change) < 0.05 else ("increasing" if change > 0 else "decreasing")
    return {
        "key": key,
        "name": points[0]["name"] if points else key,
        "points": points,
        "direction": direction,
        "note": "A change of less than 5% counts as about the same. The numbers do not explain why a value changed, "
                "and they are not a diagnosis.",
    }
