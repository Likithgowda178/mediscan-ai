"""Public metadata the frontend uses to drive the selection-first flow, plus health."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.deps import get_current_user, get_repo
from app.db.repository import Repository
from app.schemas.models import DISCLAIMER, Category, Modality
from app.services.file_validation import ALLOWED
from app.services.imaging.models import SPECS, get_model, model_status
from app.services.rf.predictor import load_artifact, rf_status

router = APIRouter(prefix="/api", tags=["meta"])


_LAB_METHOD = "OCR + rule-based validation"
# (category, modality, label, description), in pipeline order 1 to 5
_OPTIONS = [
    (Category.BLOOD_TEST, None, "Blood test", "A complete blood count: haemoglobin, white cells, platelets and more."),
    (Category.LFT, None, "Liver function test", "ALT, AST, ALP, GGT, bilirubin, albumin and protein."),
    (Category.IMAGING, Modality.ULTRASOUND, "Ultrasound", "One liver picture, compared with normal and fatty livers."),
    (Category.IMAGING, Modality.CT, "CT scan", "Abdominal slices, screened for lesion-like areas."),
    (Category.IMAGING, Modality.MRI, "MRI scan", "Abdominal T1 or T2 slices, checked for the liver."),
]


@router.get("/meta/categories")
def categories():
    """The five analysis options shown on the selection screen, one per dedicated pipeline."""
    options = []
    for n, (category, modality, label, description) in enumerate(_OPTIONS, start=1):
        dicom = modality in (Modality.CT, Modality.MRI)
        demo = modality is not None and get_model(modality).status == "demo_baseline"
        options.append({
            "id": (modality or category).value, "category": category.value,
            "modality": modality.value if modality else None,
            "label": label, "pipeline": f"Pipeline {n}",
            "kind": "Lab report" if modality is None else "Image / DICOM" if dicom else "Image",
            "description": description,
            "extensions": sorted(ALLOWED[(category, modality)]),
            "experimental": modality is not None, "demo": demo, "multi_file": dicom,
            "method": "Demo formula" if demo else SPECS[modality].display_name if modality else _LAB_METHOD,
        })
    return {"options": options, "disclaimer": DISCLAIMER}


@router.get("/health")
def health(repo: Repository = Depends(get_repo)):
    s = get_settings()
    return {
        "status": "ok",
        "database": {"backend": repo.backend_name, "reachable": repo.ping()},
        "gemini_configured": bool(s.gemini_api_key),
        "imaging_models": model_status(),
        "random_forest": rf_status(),
    }


@router.get("/ml/rf/metrics")
def rf_metrics(_user: dict = Depends(get_current_user)):
    art = load_artifact()
    if not art:
        return {"available": False}
    return {"available": True, "trained_on": art.get("trained_on"), "metrics": art.get("metrics"),
            "feature_importance": art.get("feature_importance"),
            "selected_features": art.get("selected_features")}
