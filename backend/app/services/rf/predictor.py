"""Experimental Random Forest prediction on structured liver markers (ILPD-structured).

Kept strictly separate from the rule-based flags: it predicts the *dataset's own
target label* ("liver patient" class in ILPD), never LOW/WITHIN/HIGH. Inputs are
the standardized LFT values plus age/sex supplied by the user. Values are never
invented: required markers must be present; optional ones are either derived
deterministically (A/G ratio) or imputed by the trained pipeline — and both cases
are reported back.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache

import numpy as np

from app.core.config import get_settings
from app.schemas.models import Flag, LabSection, RFPrediction

log = logging.getLogger(__name__)

MODEL_FILE = "rf_model.npz"      # the trees; rf_model.json next to it holds the scores and feature names
# training features that carry the same name as the LFT result
LAB_FEATURES = ("total_bilirubin", "direct_bilirubin", "alp", "alt", "ast", "total_protein", "albumin", "ag_ratio")
REQUIRED_LAB = {"total_bilirubin", "alp", "alt", "ast", "albumin"}
VALID_FLAGS = {Flag.LOW, Flag.WITHIN, Flag.HIGH}


@lru_cache
def load_artifact() -> dict | None:
    path = get_settings().model_path / MODEL_FILE
    if not path.exists():
        return None
    try:
        about = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
        with np.load(path) as arrays:
            return {**about, "trees": dict(arrays)}
    except Exception as exc:
        log.warning("Could not load the Random Forest %s: %s", path, exc)
        return None


def rf_status() -> dict:
    art = load_artifact()
    if not art:
        return {"available": False}
    return {"available": True, "trained_on": art.get("trained_on"),
            "test_metrics": art.get("metrics", {}).get("test")}


def _unavailable(reason: str) -> RFPrediction:
    return RFPrediction(available=False, reason=reason)


def _missing_input(selected: list[str], values: dict, age: int | None, sex: str | None) -> str | None:
    """Why the model cannot run on this report, or None if it can."""
    need = [label for feat, label, value in (("age", "age", age), ("sex_male", "sex", sex))
            if feat in selected and value is None]
    if need:
        return (f"The structured-marker model needs {' and '.join(need)}. "
                "Provide them before upload to enable this experimental prediction.")
    missing = sorted(REQUIRED_LAB - values.keys())
    if missing:
        return "Required markers missing or unreadable: " + ", ".join(missing) + ". No values were assumed."
    return None


def _features(values: dict, age: int | None, sex: str | None) -> tuple[dict[str, float], list[str]]:
    """Model inputs from the report, plus a note if the A/G ratio had to be derived."""
    feats = {f: float(values[f]) for f in LAB_FEATURES if f in values}
    if age is not None:
        feats["age"] = float(age)
    if sex is not None:
        feats["sex_male"] = float(sex == "male")
    if "ag_ratio" not in feats and feats.get("total_protein", 0) > feats["albumin"]:
        feats["ag_ratio"] = round(feats["albumin"] / (feats["total_protein"] - feats["albumin"]), 3)
        return feats, ["A/G ratio derived as Albumin / (Total Protein - Albumin)."]
    return feats, []


def predict_from_lab(lab: LabSection, age: int | None, sex: str | None) -> RFPrediction:
    art = load_artifact()
    if art is None:
        if (get_settings().model_path / MODEL_FILE).exists():
            return _unavailable("The saved Random Forest could not be loaded. "
                                "Run ml_pipelines/random_forest/train_rf.py again.")
        return _unavailable("No trained Random Forest model found. "
                            "Run ml_pipelines/random_forest/train_rf.py to create one.")
    selected: list[str] = art["selected_features"]
    values = {r.key: r.value for r in lab.results if r.flag in VALID_FLAGS and r.value is not None}
    if reason := _missing_input(selected, values, age, sex):
        return _unavailable(reason)

    feats, warnings = _features(values, age, sex)
    if "synthetic" in art["trained_on"].lower():
        warnings.insert(0, "This model was trained on SYNTHETIC demo data (no real dataset supplied). "
                           "Its output demonstrates the pipeline only.")
    imputed = [f for f in selected if f not in feats]
    if imputed:
        warnings.append("Not in report, filled with the training-set median by the model pipeline: "
                        + ", ".join(imputed) + ".")

    probability, votes = _ask_trees(art["trees"], [feats.get(f, np.nan) for f in selected])
    threshold = get_settings().rf_confidence_threshold
    confidence = max(probability, 1 - probability)
    if confidence < threshold:
        warnings.append(f"Low confidence ({confidence:.0%} < {threshold:.0%}); treat as inconclusive.")
    warnings.append("Experimental model trained on a public dataset label; probability is not a diagnosis.")

    return RFPrediction(
        available=True,
        trained_on=art["trained_on"],
        predicted_label="liver_patient_class" if probability >= 0.5 else "non_liver_patient_class",
        probability=round(probability, 4),
        vote_share=round(votes, 4),
        confidence_threshold=threshold,
        low_confidence=confidence < threshold,
        features_used={k: round(v, 3) for k, v in feats.items()},
        imputed_features=imputed,
        top_feature_importance=art["feature_importance"][:6],
        warnings=warnings,
    )


def _ask_trees(trees: dict, row: list[float]) -> tuple[float, float]:
    """Ask each tree once: the mean is the forest's probability, the share above 0.5 is its vote."""
    x = np.where(np.isnan(row), trees["medians"], row).astype(np.float32)
    node = trees["roots"]
    while (inside := trees["left"][node] >= 0).any():   # walk down all trees together until each is at a leaf
        go_left = x[trees["feature"][node]] <= trees["threshold"][node]
        node = np.where(inside, np.where(go_left, trees["left"][node], trees["right"][node]), node)
    answers = trees["probability"][node]
    return float(answers.mean()), float((answers > 0.5).mean())
