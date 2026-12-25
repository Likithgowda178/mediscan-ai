from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status

from app.core.deps import get_current_user, get_repo
from app.db.repository import Repository
from app.schemas.models import Analysis, AnalysisSummary, Category, Modality
from app.services.analysis_service import HIGHLIGHT_FILE, headline, run_analysis, user_upload_dir
from app.services.errors import PipelineError
from app.services.file_validation import UploadedFile, ext_of
from app.services.lab.extraction import render_evidence_page
from app.services.report_pdf import build_pdf
from app.services.trends import available_markers, marker_trend

router = APIRouter(prefix="/api", tags=["analyses"])


def _pipeline_error(exc: PipelineError) -> HTTPException:
    return HTTPException(422, {"code": exc.code, "message": exc.message})


@router.post("/analyses", response_model=Analysis, status_code=201)
def create_analysis(
    category: Category = Form(...),
    modality: Modality | None = Form(None),
    age: int | None = Form(None),
    sex: str | None = Form(None),
    mri_sequence: str | None = Form(None),
    files: list[UploadFile] = File(...),
    user: dict = Depends(get_current_user),
    repo: Repository = Depends(get_repo),
):
    uploads = [UploadedFile(filename=f.filename or "upload", ext=ext_of(f.filename or ""), data=f.file.read())
               for f in files]
    try:
        return run_analysis(repo, user, category, modality, uploads, age=age, sex=sex or None,
                            mri_sequence=mri_sequence or None)
    except PipelineError as exc:
        raise _pipeline_error(exc) from exc


@router.get("/analyses", response_model=list[AnalysisSummary])
def list_analyses(user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    return [AnalysisSummary(id=a["id"], created_at=a["created_at"], category=a["category"],
                            modality=a.get("modality"), original_names=a["file"]["original_names"],
                            headline=headline(a))
            for a in repo.list_analyses(user["id"])]


def _get_or_404(repo: Repository, user: dict, analysis_id: str) -> dict:
    a = repo.get_analysis(user["id"], analysis_id)
    if not a:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Analysis not found.")
    return a


@router.get("/analyses/{analysis_id}", response_model=Analysis)
def get_analysis(analysis_id: str, user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    return _get_or_404(repo, user, analysis_id)


@router.delete("/analyses/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: str, user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    _get_or_404(repo, user, analysis_id)
    repo.delete_analysis(user["id"], analysis_id)
    shutil.rmtree(user_upload_dir(user["id"], analysis_id), ignore_errors=True)
    return Response(status_code=204)


@router.get("/analyses/{analysis_id}/export.pdf")
def export_pdf(analysis_id: str, user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    a = _get_or_404(repo, user, analysis_id)
    hl = user_upload_dir(user["id"], analysis_id) / HIGHLIGHT_FILE
    pdf = build_pdf(a, user, highlight_png=hl.read_bytes() if hl.exists() else None)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="mediscan_{analysis_id[:8]}.pdf"'})


@router.get("/analyses/{analysis_id}/evidence/{page}")
def evidence_page(analysis_id: str, page: int, user: dict = Depends(get_current_user),
                  repo: Repository = Depends(get_repo)):
    """PNG of the original lab report page, in the same pixel frame as stored bboxes."""
    a = _get_or_404(repo, user, analysis_id)
    if not a.get("lab"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Evidence view is available for lab reports only.")
    stored = a["file"]["stored_names"][0]
    path = user_upload_dir(user["id"], analysis_id) / stored
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Original file is no longer stored.")
    try:
        png = render_evidence_page(path.read_bytes(), path.suffix.lower(), page)
    except PipelineError as exc:
        raise _pipeline_error(exc) from exc
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/analyses/{analysis_id}/highlight.png")
def imaging_highlight(analysis_id: str, user: dict = Depends(get_current_user),
                      repo: Repository = Depends(get_repo)):
    """Analysed slice next to its occlusion-sensitivity overlay (imaging analyses only)."""
    a = _get_or_404(repo, user, analysis_id)
    if not (a.get("imaging") or {}).get("highlight"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No visual highlight for this analysis.")
    path = user_upload_dir(user["id"], analysis_id) / HIGHLIGHT_FILE
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Highlight image is no longer stored.")
    return Response(path.read_bytes(), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/trends/markers")
def trend_markers(user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    return available_markers(repo.list_analyses(user["id"]))


@router.get("/trends/{marker_key}")
def trend(marker_key: str, user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    return marker_trend(repo.list_analyses(user["id"]), marker_key)
