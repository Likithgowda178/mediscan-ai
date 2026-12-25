"""Orchestrates one analysis: validate -> route to the selected pipeline -> explain -> store."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import get_settings
from app.db.repository import Repository
from app.schemas.models import Analysis, Category, FileInfo, Modality
from app.services.errors import PipelineError
from app.services.explanation.service import generate_explanation
from app.services.file_validation import UploadedFile, validate_uploads
from app.services.imaging.pipeline import run_imaging_pipeline
from app.services.lab.pipeline import run_lab_pipeline
from app.services.rf.predictor import predict_from_lab


HIGHLIGHT_FILE = "highlight.png"


def user_upload_dir(user_id: str, analysis_id: str) -> Path:
    return get_settings().storage_path / "uploads" / user_id / analysis_id


def run_analysis(
    repo: Repository,
    user: dict,
    category: Category,
    modality: Modality | None,
    files: list[UploadedFile],
    age: int | None = None,
    sex: str | None = None,
    mri_sequence: str | None = None,
) -> Analysis:
    settings = get_settings()
    validate_uploads(category, modality, files, settings.max_upload_mb)

    if age is not None and not 1 <= age <= 120:
        raise PipelineError("Age must be between 1 and 120.", "bad_age")
    if sex not in (None, "male", "female"):
        raise PipelineError("Sex must be 'male' or 'female' if provided.", "bad_sex")

    lab = imaging = rf = None
    highlight_png = None
    warnings: list[str] = []
    pipeline = None

    if category in (Category.BLOOD_TEST, Category.LFT):
        pipeline = category.value
        f = files[0]
        lab = run_lab_pipeline(pipeline, f.data, f.ext, sex)
        warnings += lab.warnings
        if category == Category.LFT:
            rf = predict_from_lab(lab, age, sex)
    else:
        outcome = run_imaging_pipeline(modality, [(f.filename, f.data) for f in files], mri_sequence)
        imaging, highlight_png = outcome.result, outcome.highlight_png

    explanation = generate_explanation(lab, pipeline, imaging, rf)

    analysis_id = uuid.uuid4().hex
    folder = user_upload_dir(user["id"], analysis_id)
    folder.mkdir(parents=True)
    stored = []
    for i, f in enumerate(files):
        name = f"file_{i:03d}{f.ext}"
        (folder / name).write_bytes(f.data)
        stored.append(name)
    if highlight_png:
        (folder / HIGHLIGHT_FILE).write_bytes(highlight_png)

    analysis = Analysis(
        id=analysis_id,
        user_id=user["id"],
        created_at=datetime.now(timezone.utc).isoformat(),
        category=category,
        modality=modality,
        patient_context={k: v for k, v in {"age": age, "sex": sex, "mri_sequence": mri_sequence}.items() if v},
        file=FileInfo(original_names=[f.filename for f in files], stored_names=stored,
                      kind=files[0].ext.lstrip(".")),
        lab=lab,
        imaging=imaging,
        rf_prediction=rf,
        explanation=explanation,
        warnings=warnings,
    )
    repo.insert_analysis(analysis.model_dump(mode="json"))
    return analysis


def headline(a: dict) -> str:
    if a.get("lab"):
        s = a["lab"]["summary"]
        return f"{s['HIGH']} high · {s['LOW']} low · {s['WITHIN']} within · {s['MISSING']} missing"
    if a.get("imaging"):
        im = a["imaging"]
        tag = " (demo)" if im["model_status"] == "demo_baseline" else " (unlike training scans)" \
            if im.get("unfamiliar") else ""
        return f"{im['predicted_class']} · {im['confidence']:.0%} confidence{tag}"
    return ""
