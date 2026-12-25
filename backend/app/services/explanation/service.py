"""AI Explanation & Safety Layer.

Gemini only rewrites already-validated facts in plain language. It receives the
rule-based flags, ranges and model outputs as grounding JSON and returns text only;
flags shown to the user always come from the rules engine. Every Gemini response is
checked by the safety filter; on any failure the deterministic template is used.
"""

from __future__ import annotations

import json
import logging
import time
from urllib.request import Request, urlopen

from app.core.config import get_settings
from app.schemas.models import Explanation, ImagingResult, LabResult, LabSection, RFPrediction
from app.services.explanation.fallback import build_fallback, imaging_note, ml_note
from app.services.explanation.safety import (claimed_statuses, contradicts_flag, contradicts_summary,
                                              find_violations)
from app.services.lab.rules import load_pipeline_config

log = logging.getLogger(__name__)
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models"
RETRY_PAUSE_SECONDS = 2

SYSTEM_INSTRUCTION = """You are the explanation component of MediScan AI, a NON-DIAGNOSTIC health
information tool. You explain results that have ALREADY been validated by deterministic rules
and models. Strict rules:
1. Never change, re-judge, or contradict any flag (LOW/WITHIN/HIGH) or model output you are given.
2. Never invent values, units, reference ranges, or tests. If an item is MISSING, UNREADABLE,
   UNSUPPORTED_UNIT, or NO_REFERENCE, say plainly that it could not be assessed.
3. Never diagnose ("you have ..."), never name a disease as the cause, never recommend
   medicines, doses, supplements, or treatments, and never tell the user they don't need a doctor.
4. Confidence scores are model scores, not clinical certainty. Mention low-confidence,
   experimental, demo, or synthetic-data warnings when present. Never say that a scan shows no
   abnormalities. If model_status is "demo_baseline", say that the answer has no medical meaning.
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
            "unfamiliar_image": imaging.unfamiliar,
            "experimental": imaging.experimental, "model_status": imaging.model_status,
            "warnings": imaging.warnings,
        }
    if rf is not None:
        g["random_forest"] = rf.model_dump(include={"available", "reason", "predicted_label", "probability",
                                                    "vote_share", "low_confidence", "warnings", "target_label"})
    return g


def _call_gemini(prompt: str, model: str) -> str:
    """One plain web request, the same one Google's (large) Python package would send."""
    s = get_settings()
    body = {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        # "low": rewording checked facts needs little thinking, so there is no reason to wait for more.
        # Gemini 3 and newer only; older models use thinkingBudget instead.
        "generationConfig": {"thinkingConfig": {"thinkingLevel": "low"}, "responseMimeType": "application/json"},
    }
    request = Request(f"{GEMINI_URL}/{model}:generateContent", data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json", "x-goog-api-key": s.gemini_api_key})
    with urlopen(request, timeout=s.gemini_timeout_seconds) as response:
        parts = json.load(response)["candidates"][0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def _ask_model(facts: dict, model: str) -> dict:
    """The model's reply as plain text fields. Raises on any network problem or malformed reply."""
    data = json.loads(_call_gemini("Explain these validated results for the user. Use ONLY this data:\n"
                                   + json.dumps(facts, indent=1), model))
    return {"items": {str(it["key"]): str(it["text"]).strip() for it in data.get("items") or []},
            **{k: str(data.get(k) or "").strip() for k in ("summary", "imaging_note", "ml_note")}}


def _ask_gemini(facts: dict) -> tuple[dict, str]:
    """(reply, model that wrote it). Tries the main model, the backup, then the main model once more,
    because most failures (busy, rate limit, slow network) are over in a moment."""
    s = get_settings()
    models = [m for m in dict.fromkeys((s.gemini_model, s.gemini_backup_model)) if m]
    for n, model in enumerate([*models, models[0]] if models else []):
        if n == len(models):
            time.sleep(RETRY_PAUSE_SECONDS)
        try:
            return _ask_model(facts, model), model
        except Exception as exc:  # no network, timeout, wrong key or model name, or a malformed reply
            log.warning("Gemini call failed (%s): %s", model, exc)
    raise RuntimeError("no Gemini model answered")


def _problems(reply: dict, results: dict[str, LabResult], imaging: ImagingResult | None) -> list[str]:
    """Everything in the reply that is unsafe or disagrees with the deterministic facts."""
    items, summary = reply["items"], reply["summary"]
    found = [v for text in (summary, reply["imaging_note"], reply["ml_note"], *items.values())
             for v in find_violations(text)]
    found += [f"contradiction on {k}" for k, r in results.items() if contradicts_flag(items.get(k, ""), r.flag.value)]
    if results and contradicts_summary(summary, {r.flag.value for r in results.values()}):
        found.append("contradiction in summary")
    if imaging and imaging.predicted_class != "normal" \
            and "WITHIN" in claimed_statuses(f"{summary} {reply['imaging_note']}"):
        found.append("contradiction on the scan result")
    return found


def generate_explanation(lab: LabSection | None, pipeline: str | None, imaging: ImagingResult | None,
                         rf: RFPrediction | None) -> Explanation:
    def template(note: str) -> Explanation:
        return build_fallback(lab, pipeline, imaging, rf, notes=[note])

    if not get_settings().gemini_api_key:
        return template("Template explanation (no Gemini API key configured).")
    try:
        reply, model = _ask_gemini(_grounding(lab, pipeline, imaging, rf))
    except RuntimeError:
        return template("Gemini was unavailable; template explanation used.")

    results = {r.key: r for r in lab.results} if lab else {}
    if problems := _problems(reply, results, imaging):
        log.info("Gemini output rejected by the safety filter: %s", problems)
        blocked = template("Gemini output was rejected by the safety filter; template explanation used.")
        blocked.safety_filtered = True
        return blocked
    if not reply["summary"] or any(not reply["items"].get(k) for k in results):
        return template("Gemini output was incomplete; template explanation used.")

    # Flags and missing notes are attached here, never left to the LLM.
    return Explanation(
        source="gemini",
        model=model,
        summary=reply["summary"],
        items=[{"key": k, "name": r.name, "flag": r.flag.value, "text": reply["items"][k]} for k, r in results.items()],
        imaging_note=(reply["imaging_note"] or imaging_note(imaging)) if imaging else None,
        ml_note=(reply["ml_note"] or ml_note(rf)) if rf else None,
        notes=["Explanation generated by Gemini from validated data and checked by the safety filter."],
    )
