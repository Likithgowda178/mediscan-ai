"""Biomarker trends across a user's history (descriptive only, never diagnostic)."""

from __future__ import annotations

from datetime import datetime

from app.schemas.models import Flag

VALID = {Flag.LOW.value, Flag.WITHIN.value, Flag.HIGH.value}


def _parse_date(s: str | None) -> str | None:
    if not s:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d", "%d/%m/%y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def available_markers(analyses: list[dict]) -> list[dict]:
    seen: dict[str, dict] = {}
    for a in analyses:
        lab = a.get("lab")
        if not lab:
            continue
        for r in lab["results"]:
            if r["flag"] in VALID:
                m = seen.setdefault(r["key"], {"key": r["key"], "name": r["name"], "count": 0,
                                               "category": a["category"]})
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
                date = _parse_date(lab.get("report_date")) or a["created_at"][:10]
                points.append({"analysis_id": a["id"], "date": date, "value": r["value"], "unit": r["unit"],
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
        "note": "Trend describes how the numbers changed between reports (±5% = stable). "
                "It does not explain why, and is not a diagnosis.",
    }
