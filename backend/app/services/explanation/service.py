"""AI Explanation & Safety Layer.

Gemini only rewrites already-validated facts in plain language. It receives the
rule-based flags, ranges and model outputs as grounding JSON and returns text only;
flags shown to the user always come from the rules engine. Every Gemini response is
checked by the safety filter; on any failure the deterministic template is used.
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout

from app.core.config import get_settings
from app.schemas.models import Explanation, ImagingResult, LabSection, RFPrediction
from app.services.explanation.fallback import build_fallback, imaging_note, ml_note
from app.services.explanation.safety import contradicts_flag, find_violations
from app.services.lab.rules import load_pipeline_config

log = logging.getLogger(__name__)
_pool = ThreadPoolExecutor(max_workers=2)

SYSTEM_INSTRUCTION = """You are the explanation component of MediScan AI, a NON-DIAGNOSTIC health
information tool. You explain results that have ALREADY been validated by deterministic rules
and models. Strict rules:
1. Never change, re-judge, or contradict any flag (LOW/WITHIN/HIGH) or model output you are given.
2. Never invent values, units, reference ranges, or tests. If an item is MISSING, UNREADABLE,
   UNSUPPORTED_UNIT, or NO_REFERENCE, say plainly that it could not be assessed.
3. Never diagnose ("you have ..."), never name a disease as the cause, never recommend
   medicines, doses, supplements, or treatments, and never tell the user they don't need a doctor.
4. Confidence scores are model scores, not clinical certainty. Mention low-confidence,
   experimental, demo, or synthetic-data warnings when present.
5. Use plain, calm, jargon-free language a non-medical reader understands. 1-3 sentences per item.
6. Encourage discussing results with a qualified healthcare professional.
Respond ONLY with JSON: {"summary": str, "items": [{"key": str, "text": str}],
"imaging_note": str|null, "ml_note": str|null}"""


def _grounding(lab: LabSection | None, pipeline: str | None, imaging: ImagingResult | None,
               rf: RFPrediction | None) -> dict:
    g: dict = {}
    if lab is not None and pipeline:
        tests = load_pipeline_config(pipeline)["tests"]
        g["lab_category"] = pipeline
        g["lab_results"] = [
            {"key": r.key, "name": r.name, "value": r.value, "unit": r.unit, "flag": r.flag.value,
             "reference_low": r.reference_low, "reference_high": r.reference_high,
             "reference_source": r.reference_source, "notes": r.notes,
             "what_it_is": tests[r.key]["description"]}
            for r in lab.results
        ]
    if imaging is not None:
        g["imaging"] = {
            "modality": imaging.modality.value, "predicted_class": imaging.predicted_class,
            "confidence": imaging.confidence, "low_confidence": imaging.low_confidence,
            "experimental": imaging.experimental, "model_status": imaging.model_status,
            "warnings": imaging.warnings,
        }
    if rf is not None:
        g["random_forest"] = rf.model_dump(include={"available", "reason", "predicted_label", "probability",
                                                    "vote_share", "low_confidence", "warnings", "target_label"})
    return g


def _call_gemini(prompt: str) -> str:
    from google import genai
    from google.genai import types

    s = get_settings()
    client = genai.Client(api_key=s.gemini_api_key)
    resp = client.models.generate_content(
        model=s.gemini_model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            temperature=0.2,
            response_mime_type="application/json",
        ),
    )
    return resp.text or ""


def generate_explanation(lab: LabSection | None, pipeline: str | None, imaging: ImagingResult | None,
                         rf: RFPrediction | None) -> Explanation:
    s = get_settings()
    if not s.gemini_api_key:
        return build_fallback(lab, pipeline, imaging, rf,
                              notes=["Template explanation (no Gemini API key configured)."])

    grounding = _grounding(lab, pipeline, imaging, rf)
    prompt = ("Explain these validated results for the user. Use ONLY this data:\n"
              + json.dumps(grounding, indent=1))
    try:
        raw = _pool.submit(_call_gemini, prompt).result(timeout=s.gemini_timeout_seconds)
        data = json.loads(raw)
    except FuturesTimeout:
        return build_fallback(lab, pipeline, imaging, rf, notes=["Gemini timed out; template explanation used."])
    except Exception as exc:
        log.warning("Gemini call failed: %s", exc)
        return build_fallback(lab, pipeline, imaging, rf,
                              notes=["Gemini was unavailable; template explanation used."])

    # ---- validate the LLM output against the deterministic facts
    flags = {r.key: r for r in lab.results} if lab else {}
    items, problems = [], []
    seen = set()
    for it in data.get("items", []) or []:
        key = str(it.get("key", ""))
        text = str(it.get("text", "")).strip()
        if key not in flags or key in seen or not text:
            continue
        seen.add(key)
        if contradicts_flag(text, flags[key].flag.value):
            problems.append(f"contradiction on {key}")
        problems += find_violations(text)
        items.append({"key": key, "name": flags[key].name, "flag": flags[key].flag.value, "text": text})

    summary = str(data.get("summary", "")).strip()
    img_note = data.get("imaging_note") if imaging else None
    rf_text = data.get("ml_note") if rf else None
    for t in (summary, img_note or "", rf_text or ""):
        problems += find_violations(t)

    if problems or not summary or (lab and len(items) < len(flags)):
        reason = "safety filter" if problems else "incomplete response"
        log.info("Gemini output rejected (%s): %s", reason, problems)
        fb = build_fallback(lab, pipeline, imaging, rf,
                            notes=[f"Gemini output was rejected by the {reason}; template explanation used."])
        fb.safety_filtered = bool(problems)
        return fb

    # Mandatory warnings are re-attached deterministically, never left to the LLM.
    return Explanation(
        source="gemini",
        model=s.gemini_model,
        summary=summary,
        items=items,
        imaging_note=(str(img_note) if img_note else imaging_note(imaging)) if imaging else None,
        ml_note=(str(rf_text) if rf_text else ml_note(rf)) if rf else None,
        notes=["Explanation generated by Gemini from validated data and checked by the safety filter."],
    )
