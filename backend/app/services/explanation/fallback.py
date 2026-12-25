"""Deterministic template explanations (used without a Gemini key, or when the
LLM output fails the safety filter). Built only from validated data."""

from __future__ import annotations

from app.schemas.models import Explanation, ImagingResult, LabResult, LabSection, RFPrediction
from app.services.lab.rules import load_pipeline_config

_LABEL_TEXT = {
    "normal": "a normal-looking liver",
    "fatty_liver": "signs that it links to fatty liver",
    "no_lesion_detected": "no lesion-like area",
    "lesion_suspected": "an area that may be lesion-like",
    "liver_not_in_slice": "no liver tissue in these slices",
    "liver_in_slice": "liver tissue in these slices",
}
_SCAN_NAME = {"ultrasound": "ultrasound", "ct": "CT", "mri": "MRI"}


def _fmt(x: float | None) -> str:
    return "—" if x is None else f"{x:g}"


def explain_lab_item(r: LabResult, description: str) -> str:
    unit = "" if r.unit in (None, "ratio") else f" {r.unit}"
    if r.reference_low is None:
        rng = f"up to {_fmt(r.reference_high)}{unit}"
    elif r.reference_high is None:
        rng = f"{_fmt(r.reference_low)}{unit} or more"
    else:
        rng = f"{_fmt(r.reference_low)}–{_fmt(r.reference_high)}{unit}"
    src = "the range printed on your report" if r.reference_source == "report" else "MediScan's default adult range"
    flag = r.flag.value
    if flag == "WITHIN":
        core = f"Your value of {_fmt(r.value)}{unit} is within {src} ({rng})."
    elif flag == "HIGH":
        core = f"Your value of {_fmt(r.value)}{unit} is above {src} ({rng})."
    elif flag == "LOW":
        core = f"Your value of {_fmt(r.value)}{unit} is below {src} ({rng})."
    elif flag == "MISSING":
        core = "This test was not found in the report, so nothing can be said about it."
    elif flag == "UNREADABLE":
        core = "The value could not be read reliably, so it was not interpreted. Please check the original report."
    elif flag == "UNSUPPORTED_UNIT":
        core = f"The unit '{r.raw_unit or 'missing'}' is not supported, so the value was not compared."
    else:
        core = "No reference range was available, so the value was not compared."
    tail = ""
    if flag in ("HIGH", "LOW"):
        tail = (" A single out-of-range result can have many causes, including temporary ones; "
                "a doctor can interpret it alongside your history.")
    return f"{description} {core}{tail}"


def lab_explanations(lab: LabSection, pipeline: str) -> tuple[str, list[dict]]:
    tests = load_pipeline_config(pipeline)["tests"]
    items = [{"key": r.key, "name": r.name, "flag": r.flag.value,
              "text": explain_lab_item(r, tests[r.key]["description"])} for r in lab.results]
    return _lab_summary(lab), items


def _lab_summary(lab: LabSection) -> str:
    names = {flag: [r.name for r in lab.results if r.flag.value == flag] for flag in lab.summary}
    parts = [f"{where} the range: {', '.join(names[flag])}."
             for flag, where in (("HIGH", "Above"), ("LOW", "Below")) if names[flag]]
    if within := len(names["WITHIN"]):
        rest = "The other" if parts else "The only" if within == 1 else "All"
        parts.append(f"{rest} checked value is within its range." if within == 1 else
                     f"{rest} {within} checked values are within their range.")
    unchecked = [name for flag in ("UNREADABLE", "UNSUPPORTED_UNIT", "NO_REFERENCE", "MISSING") for name in names[flag]]
    if len(unchecked) > 4:
        parts.append(f"{len(unchecked)} tests were not in the report or could not be read.")
    elif unchecked:
        parts.append(f"Not checked: {', '.join(unchecked)}.")
    return " ".join(parts)


def _imaging_summary(img: ImagingResult) -> str:
    seen = _LABEL_TEXT.get(img.predicted_class, img.predicted_class.replace("_", " "))
    scan = _SCAN_NAME[img.modality.value]
    if img.model_status == "demo_baseline":
        return (f"There is no trained {scan} model yet. A simple demo formula gave the answer “{seen}”, "
                "which has no medical meaning.")
    summary = f"The {scan} model sees {seen}, with a confidence score of {img.confidence:.0%}."
    if img.unfamiliar:
        summary += " The image looks different from the scans it was trained on, so the result is inconclusive."
    elif img.low_confidence:
        summary += " That is below the score it needs, so the result is inconclusive."
    return summary


_SCAN_REVIEW = "Scans must always be read by a radiologist or doctor. This check is experimental."


def imaging_note(img: ImagingResult) -> str:
    return f"{_imaging_summary(img)} {_SCAN_REVIEW}"


def ml_note(rf: RFPrediction) -> str:
    if not rf.available:
        return f"This experimental AI model did not run. {rf.reason}"
    return (f"An experimental Random Forest trained on a public liver-patient dataset gave a probability of "
            f"{rf.probability:.0%} for that dataset's 'liver patient' class ({rf.vote_share:.0%} of trees agreed). "
            "This is a statistical pattern, separate from the checked values, and not a diagnosis.")


def build_fallback(lab: LabSection | None, pipeline: str | None, imaging: ImagingResult | None,
                   rf: RFPrediction | None, notes: list[str] | None = None) -> Explanation:
    summary_parts, items = [], []
    if lab is not None and pipeline:
        s, items = lab_explanations(lab, pipeline)
        summary_parts.append(s)
    if imaging:
        summary_parts.append(_imaging_summary(imaging))
    rf_note = ml_note(rf) if rf else None
    summary_parts.append("Please discuss these results with a qualified healthcare professional.")
    return Explanation(source="fallback", summary=" ".join(summary_parts), items=items,
                       imaging_note=_SCAN_REVIEW if imaging else None, ml_note=rf_note, notes=notes or [])
