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
from app.services.lab.rules import load_pipeline_config
from app.services.rf.predictor import rf_status

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/meta/categories")
def categories():
    lab_info = {}
    for key in ("blood_test", "lft"):
        cfg = load_pipeline_config(key)
        lab_info[key] = {
            "title": cfg["title"],
            "tests": [{"key": k, "name": t["name"], "unit": t["unit"], "core": t.get("core", False)}
                      for k, t in cfg["tests"].items()],
        }
    modality_label = {"ultrasound": "Ultrasound", "ct": "CT Scan", "mri": "MRI Scan"}
    modality_desc = {
        "ultrasound": "B-mode liver ultrasound image (normal vs fatty liver).",
        "ct": "Abdominal CT slice image or DICOM series (experimental lesion screen).",
        "mri": "Abdominal MRI slice image or DICOM series, T1/T2 (experimental).",
    }
    # The five analysis options shown on the selection screen, one per dedicated pipeline.
    options = [
        {"id": "blood_test", "category": Category.BLOOD_TEST.value, "modality": None,
         "label": "Blood Test", "pipeline": "Pipeline 1", "kind": "Lab report",
         "description": "CBC-style lab report: Haemoglobin, WBC, Platelets and more.",
         "extensions": sorted(ALLOWED[(Category.BLOOD_TEST, None)]), "experimental": False,
         "multi_file": False, "method": "OCR + rule-based validation"},
        {"id": "lft", "category": Category.LFT.value, "modality": None,
         "label": "Liver Function Test", "pipeline": "Pipeline 2", "kind": "Lab report",
         "description": "ALT, AST, ALP, GGT, Bilirubin (total/direct), Albumin.",
         "extensions": sorted(ALLOWED[(Category.LFT, None)]), "experimental": False,
         "multi_file": False, "method": "OCR + rule-based validation"},
    ]
    for n, m in enumerate(Modality, start=3):
        options.append({
            "id": m.value, "category": Category.IMAGING.value, "modality": m.value,
            "label": modality_label[m.value], "pipeline": f"Pipeline {n}",
            "kind": "Image" if m == Modality.ULTRASOUND else "Image / DICOM",
            "description": modality_desc[m.value],
            "extensions": sorted(ALLOWED[(Category.IMAGING, m)]),
            "experimental": SPECS[m].experimental, "multi_file": m != Modality.ULTRASOUND,
            "method": SPECS[m].display_name,
        })
    return {
        "options": options,
        "categories": [
            {"id": Category.BLOOD_TEST.value, "label": "Blood Test", "pipeline": "Pipeline 1",
             "description": "CBC-style lab report: Haemoglobin, WBC, Platelets and more.",
             "extensions": sorted(ALLOWED[(Category.BLOOD_TEST, None)]), **lab_info["blood_test"]},
            {"id": Category.LFT.value, "label": "Liver Function Test", "pipeline": "Pipeline 2",
             "description": "ALT, AST, ALP, GGT, Bilirubin (total/direct), Albumin.",
             "extensions": sorted(ALLOWED[(Category.LFT, None)]), **lab_info["lft"]},
            {"id": Category.IMAGING.value, "label": "Imaging", "pipeline": "Pipelines 3-5",
             "description": "Ultrasound, CT Scan or MRI Scan — choose the modality next.",
             "extensions": []},
        ],
        "modalities": [
            {"id": m.value, "label": modality_label[m.value],
             "extensions": sorted(ALLOWED[(Category.IMAGING, m)]),
             "experimental": SPECS[m].experimental, "model": SPECS[m].display_name,
             "classes": list(SPECS[m].labels), "context": SPECS[m].dataset_context,
             "multi_file": m != Modality.ULTRASOUND}
            for m in Modality
        ],
        "disclaimer": DISCLAIMER,
    }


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
    from app.services.rf.predictor import load_artifact

    art = load_artifact()
    if not art:
        return {"available": False}
    return {"available": True, "trained_on": art.get("trained_on"), "metrics": art.get("metrics"),
            "feature_importance": art.get("feature_importance"),
            "selected_features": art.get("selected_features")}
