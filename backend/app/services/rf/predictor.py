"""Experimental Random Forest prediction on structured liver markers (ILPD-structured).

Kept strictly separate from the rule-based flags: it predicts the *dataset's own
target label* ("liver patient" class in ILPD), never LOW/WITHIN/HIGH. Inputs are
the standardized LFT values plus age/sex supplied by the user. Values are never
invented: required markers must be present; optional ones are either derived
deterministically (A/G ratio) or imputed by the trained pipeline — and both cases
are reported back.
"""

from __future__ import annotations

import logging
from functools import lru_cache

import numpy as np

from app.core.config import get_settings
from app.schemas.models import Flag, LabSection, RFPrediction

log = logging.getLogger(__name__)

MODEL_FILE = "rf_model.joblib"
# training feature name -> LFT result key
LAB_FEATURES = {
    "total_bilirubin": "total_bilirubin",
    "direct_bilirubin": "direct_bilirubin",
    "alp": "alp",
    "alt": "alt",
    "ast": "ast",
    "total_protein": "total_protein",
    "albumin": "albumin",
    "ag_ratio": "ag_ratio",
}
REQUIRED_LAB = {"total_bilirubin", "alp", "alt", "ast", "albumin"}
VALID_FLAGS = {Flag.LOW, Flag.WITHIN, Flag.HIGH}


@lru_cache
def load_artifact() -> dict | None:
    path = get_settings().model_path / MODEL_FILE
    if not path.exists():
        return None
    try:
        import joblib

        return joblib.load(path)
    except Exception as exc:
        log.warning("Could not load RF artifact %s: %s", path, exc)
        return None


def rf_status() -> dict:
    art = load_artifact()
    if not art:
        return {"available": False}
    return {"available": True, "trained_on": art.get("trained_on"),
            "test_metrics": art.get("metrics", {}).get("test")}


def predict_from_lab(lab: LabSection, age: int | None, sex: str | None) -> RFPrediction:
    art = load_artifact()
    if art is None:
        return RFPrediction(available=False, reason="No trained Random Forest model found. "
                            "Run ml_pipelines/random_forest/train_rf.py to create one.")
    selected: list[str] = art["selected_features"]
    need = [label for feat, label, ok in (("age", "age", age is not None),
                                          ("sex_male", "sex", sex in ("male", "female")))
            if feat in selected and not ok]
    if need:
        return RFPrediction(available=False, reason=f"The structured-marker model needs {' and '.join(need)}. "
                            "Provide them before upload to enable this experimental prediction.")

    values = {r.key: r.value for r in lab.results if r.flag in VALID_FLAGS and r.value is not None}
    missing_req = sorted(k for k in REQUIRED_LAB if k not in values)
    if missing_req:
        return RFPrediction(available=False, reason="Required markers missing or unreadable: "
                            + ", ".join(missing_req) + ". No values were assumed.")

    warnings: list[str] = []
    feats: dict[str, float | str] = {}
    if age is not None:
        feats["age"] = float(age)
    if sex in ("male", "female"):
        feats["sex_male"] = 1.0 if sex == "male" else 0.0
    for f, key in LAB_FEATURES.items():
        if key in values:
            feats[f] = float(values[key])
    if "ag_ratio" not in feats and "total_protein" in feats and feats["total_protein"] > feats["albumin"]:
        feats["ag_ratio"] = round(feats["albumin"] / (feats["total_protein"] - feats["albumin"]), 3)
        warnings.append("A/G ratio derived as Albumin / (Total Protein - Albumin).")

    imputed =[f for f in selected if f not in feats]
    if imputed:
        warnings.append("Not in report, filled with the training-set median by the model pipeline: "
                        + ", ".join(imputed) + ".")
    import pandas as pd

    row = pd.DataFrame([[feats.get(f, np.nan) for f in selected]], columns=selected, dtype=float)

    pipe = art["pipeline"]
    proba = float(pipe.predict_proba(row)[0][list(pipe.classes_).index(1)])
    rf = pipe.named_steps["rf"]
    xt = pipe[:-1].transform(row)
    votes = np.mean([float(t.predict(xt)[0]) == 1.0 for t in rf.estimators_])

    threshold = get_settings().rf_confidence_threshold
    conf = max(proba, 1 - proba)
    low = conf < threshold
    if low:
        warnings.append(f"Low confidence ({conf:.0%} < {threshold:.0%}); treat as inconclusive.")
    warnings.append("Experimental model trained on a public dataset label; probability is not a diagnosis.")
    if "synthetic" in str(art.get("trained_on", "")).lower():
        warnings.insert(0, "This model was trained on SYNTHETIC demo data (no real dataset supplied). "
                           "Its output demonstrates the pipeline only.")

    return RFPrediction(
        available=True,
        trained_on=art.get("trained_on"),
        predicted_label="liver_patient_class" if proba >= 0.5 else "non_liver_patient_class",
        probability=round(proba, 4),
        vote_share=round(float(votes), 4),
        confidence_threshold=threshold,
        low_confidence=low,
        features_used={k: (round(v, 3) if isinstance(v, float) else v) for k, v in feats.items()},
        imputed_features=imputed,
        top_feature_importance=art.get("feature_importance", [])[:6],
        warnings=warnings,
    )
