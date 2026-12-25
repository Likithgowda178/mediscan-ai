"""Deterministic template explanations (used without a Gemini key, or when the
LLM output fails the safety filter). Built only from validated data."""

from __future__ import annotations

from app.schemas.models import Explanation, ImagingResult, LabResult, LabSection, RFPrediction
from app.services.lab.rules import load_pipeline_config

_LABEL_TEXT = {
    "normal": "a normal-appearing liver",
    "fatty_liver": "an appearance the model associates with fatty liver",
    "no_lesion_detected": "no lesion-like region detected",
    "lesion_suspected": "a region the model flags as possibly lesion-like",
    "liver_not_in_slice": "liver tissue not detected in the analysed slices",
    "liver_in_slice": "liver tissue detected in the analysed slices",
}


def _fmt(x: float | None) -> str:
    return "—" if x is None else f"{x:g}"


def explain_lab_item(r: LabResult, description: str) -> str:
    if r.reference_low is None:
        rng = f"up to {_fmt(r.reference_high)} {r.unit or ''}".strip()
    elif r.reference_high is None:
        rng = f"{_fmt(r.reference_low)} or more {r.unit or ''}".strip()
    else:
        rng = f"{_fmt(r.reference_low)}–{_fmt(r.reference_high)} {r.unit or ''}".strip()
    src = "the range printed on your report" if r.reference_source == "report" else "MediScan's default adult range"
    flag = r.flag.value
    if flag == "WITHIN":
        core = f"Your value of {_fmt(r.value)} {r.unit} is within {src} ({rng})."
    elif flag == "HIGH":
        core = f"Your value of {_fmt(r.value)} {r.unit} is above {src} ({rng})."
    elif flag == "LOW":
        core = f"Your value of {_fmt(r.value)} {r.unit} is below {src} ({rng})."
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
    s = lab.summary
    summary = (f"{s['WITHIN']} value(s) are within range, {s['HIGH']} above and {s['LOW']} below range "
               f"according to the rule-based check.")
    extra = s["MISSING"] + s["UNREADABLE"] + s["UNSUPPORTED_UNIT"] + s["NO_REFERENCE"]
    if extra:
        summary += f" {extra} item(s) could not be assessed (missing, unreadable, or unsupported)."
    return summary, items


def imaging_note(img: ImagingResult) -> str:
    desc = _LABEL_TEXT.get(img.predicted_class, img.predicted_class.replace("_", " "))
    note = (f"The {img.modality.value.upper() if img.modality.value != 'ultrasound' else 'ultrasound'} "
            f"model output is '{img.predicted_class}' ({desc}) with a confidence score of "
            f"{img.confidence:.0%}. ")
    if img.model_status == "demo_baseline":
        note += "This came from an untrained demo heuristic, so it has no clinical meaning. "
    if img.unfamiliar:
        note += ("The image looks different from the scans the model was trained on, so the result should be "
                 "treated as inconclusive. ")
    elif img.low_confidence:
        note += "The confidence is below the threshold, so the result should be treated as inconclusive. "
    if img.experimental:
        note += "This is an experimental component. "
    note += "Imaging findings must be reviewed by a radiologist or doctor."
    return note


def ml_note(rf: RFPrediction) -> str:
    if not rf.available:
        return f"The experimental structured-marker model did not run: {rf.reason}"
    return (f"An experimental Random Forest trained on a public liver-patient dataset gave a probability of "
            f"{rf.probability:.0%} for that dataset's 'liver patient' class ({rf.vote_share:.0%} of trees agreed). "
            "This is a statistical pattern match, separate from the rule-based flags, and is not a diagnosis.")


def build_fallback(lab: LabSection | None, pipeline: str | None, imaging: ImagingResult | None,
                   rf: RFPrediction | None, notes: list[str] | None = None) -> Explanation:
    summary_parts, items = [], []
    if lab is not None and pipeline:
        s, items = lab_explanations(lab, pipeline)
        summary_parts.append(s)
    img_note = imaging_note(imaging) if imaging else None
    if imaging:
        summary_parts.append(img_note.split(". ")[0] + ".")
    rf_note = ml_note(rf) if rf else None
    summary_parts.append("Please discuss these results with a qualified healthcare professional.")
    return Explanation(source="fallback", summary=" ".join(summary_parts), items=items,
                       imaging_note=img_note, ml_note=rf_note, notes=notes or [])
