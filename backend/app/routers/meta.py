"""Public metadata the frontend uses to drive the selection-first flow, plus health."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.core.config import get_settings
from app.core.deps import get_current_user, get_repo
from app.db.repository import Repository
from app.schemas.models import DISCLAIMER, Category, Modality
from app.services.file_validation import ALLOWED
from app.services.imaging.models import SPECS, model_status
from app.services.lab.extraction import available_ocr_engines
from app.services.rf.predictor import load_artifact, rf_status

router = APIRouter(prefix="/api", tags=["meta"])


_LAB_METHOD = "OCR + rule-based validation"
# (category, modality, label, description), in pipeline order 1 to 5
_OPTIONS = [
    (Category.BLOOD_TEST, None, "Blood Test", "CBC-style lab report: Haemoglobin, WBC, Platelets and more."),
    (Category.LFT, None, "Liver Function Test", "ALT, AST, ALP, GGT, Bilirubin (total/direct), Albumin."),
    (Category.IMAGING, Modality.ULTRASOUND, "Ultrasound", "B-mode liver ultrasound image (normal vs fatty liver)."),
    (Category.IMAGING, Modality.CT, "CT Scan", "Abdominal CT slice image or DICOM series (experimental lesion screen)."),
    (Category.IMAGING, Modality.MRI, "MRI Scan", "Abdominal MRI slice image or DICOM series, T1/T2 (experimental)."),
]


@router.get("/meta/categories")
def categories():
    """The five analysis options shown on the selection screen, one per dedicated pipeline."""
    options = []
    for n, (category, modality, label, description) in enumerate(_OPTIONS, start=1):
        dicom = modality in (Modality.CT, Modality.MRI)
        options.append({
            "id": (modality or category).value, "category": category.value,
            "modality": modality.value if modality else None,
            "label": label, "pipeline": f"Pipeline {n}",
            "kind": "Lab report" if modality is None else "Image / DICOM" if dicom else "Image",
            "description": description,
            "extensions": sorted(ALLOWED[(category, modality)]),
            "experimental": modality is not None, "multi_file": dicom,
            "method": SPECS[modality].display_name if modality else _LAB_METHOD,
        })
    return {"options": options, "disclaimer": DISCLAIMER}


@router.get("/health")
def health(repo: Repository = Depends(get_repo)):
    s = get_settings()
    return {
        "status": "ok",
        "database": {"backend": repo.backend_name, "reachable": repo.ping()},
        "ocr_engines": available_ocr_engines(),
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
