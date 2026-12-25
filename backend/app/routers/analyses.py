from __future__ import annotations

from pathlib import PurePath
from typing import Annotated

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Path, Response, UploadFile, status
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from app.core.deps import get_current_user, get_repo
from app.db.repository import Repository
from app.schemas.models import Analysis, AnalysisSummary, Category, Modality
from app.services.analysis_service import HIGHLIGHT_FILE, headline, run_analysis, upload_folder
from app.services.errors import PipelineError
from app.services.file_validation import UploadedFile, ext_of
from app.services.lab.extraction import render_evidence_page
from app.services.report_pdf import build_pdf
from app.services.trends import available_markers, marker_trend

router = APIRouter(prefix="/api", tags=["analyses"])

# Vercel accepts at most 4.5 MB per request, so the browser sends anything larger in parts of 4 MB.
PART_BYTES, MAX_PARTS = 4 * 1024 * 1024, 30
UPLOAD_ID = "^[0-9a-f]{32}$"


class SentFile(BaseModel):
    name: str
    size: int = Field(ge=0)


_sent_files = TypeAdapter(list[SentFile])


def _pipeline_error(exc: PipelineError) -> HTTPException:
    return HTTPException(422, {"code": exc.code, "message": exc.message})


def _parts_folder(user: dict) -> str:
    return f"parts/{user['id']}"


@router.put("/uploads/{upload_id}/{part}", status_code=204)
def upload_part(upload_id: Annotated[str, Path(pattern=UPLOAD_ID)], part: Annotated[int, Path(ge=0, lt=MAX_PARTS)],
                data: Annotated[bytes, Body(media_type="application/octet-stream")],
                user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    if len(data) > PART_BYTES:
        raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Each part can be at most 4 MB.")
    repo.save_file(f"{_parts_folder(user)}/{upload_id}/{part:03d}", data)


def _join_parts(repo: Repository, user: dict, upload_id: str, sent_files: str) -> list[UploadedFile]:
    """The browser sends the files one after another as a single stream; cut it into files again."""
    parts = []
    while (part := repo.read_file(f"{_parts_folder(user)}/{upload_id}/{len(parts):03d}")) is not None:
        parts.append(part)
    stream, files, start = b"".join(parts), [], 0
    try:
        sent = _sent_files.validate_json(sent_files)
    except ValidationError as exc:
        raise PipelineError("The list of file names and sizes is not valid.", "incomplete_upload") from exc
    for f in sent:
        files.append(UploadedFile(filename=f.name, ext=ext_of(f.name), data=stream[start:start + f.size]))
        start += f.size
    if start != len(stream):
        raise PipelineError("The upload did not arrive completely. Please try again.", "incomplete_upload")
    return files


@router.post("/analyses", response_model=Analysis, status_code=201)
def create_analysis(
    category: Category = Form(...),
    modality: Modality | None = Form(None),
    age: int | None = Form(None),
    sex: str | None = Form(None),
    mri_sequence: str | None = Form(None),
    files: list[UploadFile] = File([]),
    upload_id: str | None = Form(None, pattern=UPLOAD_ID, description="instead of files: an upload sent in parts"),
    sent_files: str | None = Form(None, description='with upload_id: [{"name": "scan.zip", "size": 123}, ...]'),
    user: dict = Depends(get_current_user),
    repo: Repository = Depends(get_repo),
):
    try:
        if upload_id and sent_files:
            uploads = _join_parts(repo, user, upload_id, sent_files)
        else:
            uploads = [UploadedFile(filename=f.filename or "upload", ext=ext_of(f.filename or ""), data=f.file.read())
                       for f in files]
        return run_analysis(repo, user, category, modality, uploads, age=age, sex=sex or None,
                            mri_sequence=mri_sequence or None)
    except PipelineError as exc:
        raise _pipeline_error(exc) from exc
    finally:
        if upload_id:
            repo.delete_files(_parts_folder(user))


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
    repo.delete_files(upload_folder(user["id"], analysis_id))
    return Response(status_code=204)


@router.get("/analyses/{analysis_id}/export.pdf")
def export_pdf(analysis_id: str, user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    a = _get_or_404(repo, user, analysis_id)
    pdf = build_pdf(a, user, highlight_png=repo.read_file(f"{upload_folder(user['id'], analysis_id)}/{HIGHLIGHT_FILE}"))
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="mediscan_{analysis_id[:8]}.pdf"'})


@router.get("/analyses/{analysis_id}/evidence/{page}")
def evidence_page(analysis_id: str, page: int, user: dict = Depends(get_current_user),
                  repo: Repository = Depends(get_repo)):
    """A page of the original lab report. The stored bboxes are in pixels of a page X-Page-Width wide."""
    a = _get_or_404(repo, user, analysis_id)
    if not a.get("lab"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Evidence view is available for lab reports only.")
    stored = a["file"]["stored_names"][0]
    data = repo.read_file(f"{upload_folder(user['id'], analysis_id)}/{stored}")
    if data is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Original file is no longer stored.")
    try:
        jpeg, page_width = render_evidence_page(data, PurePath(stored).suffix, page)
    except PipelineError as exc:
        raise _pipeline_error(exc) from exc
    return Response(jpeg, media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=3600", "X-Page-Width": str(page_width)})


@router.get("/analyses/{analysis_id}/highlight.png")
def imaging_highlight(analysis_id: str, user: dict = Depends(get_current_user),
                      repo: Repository = Depends(get_repo)):
    """Analysed slice next to its occlusion-sensitivity overlay (imaging analyses only)."""
    a = _get_or_404(repo, user, analysis_id)
    if not (a.get("imaging") or {}).get("highlight"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No visual highlight for this analysis.")
    png = repo.read_file(f"{upload_folder(user['id'], analysis_id)}/{HIGHLIGHT_FILE}")
    if png is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Highlight image is no longer stored.")
    return Response(png, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/trends/markers")
def trend_markers(user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    return available_markers(repo.list_analyses(user["id"]))


@router.get("/trends/{marker_key}")
def trend(marker_key: str, user: dict = Depends(get_current_user), repo: Repository = Depends(get_repo)):
    return marker_trend(repo.list_analyses(user["id"]), marker_key)
