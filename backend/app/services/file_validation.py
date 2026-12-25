"""Selection-first upload validation.

The user's explicit category (and modality) decides which file types are allowed.
We never guess the category from the file; a mismatch is rejected.
"""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from app.schemas.models import Category, Modality
from app.services.errors import PipelineError

LAB_EXTS = {".pdf", ".jpg", ".jpeg", ".png"}
ALLOWED: dict[tuple[Category, Modality | None], set[str]] = {
    (Category.BLOOD_TEST, None): LAB_EXTS,
    (Category.LFT, None): LAB_EXTS,
    (Category.IMAGING, Modality.ULTRASOUND): {".jpg", ".jpeg", ".png"},
    (Category.IMAGING, Modality.CT): {".dcm", ".zip", ".jpg", ".jpeg", ".png"},
    (Category.IMAGING, Modality.MRI): {".dcm", ".zip", ".jpg", ".jpeg", ".png"},
}

# Magic-byte signatures so a renamed file is caught, not just a wrong extension.
_SIGNATURES = {
    ".pdf": [b"%PDF"],
    ".png": [b"\x89PNG\r\n\x1a\n"],
    ".jpg": [b"\xff\xd8\xff"],
    ".jpeg": [b"\xff\xd8\xff"],
    ".zip": [b"PK\x03\x04"],
}


@dataclass
class UploadedFile:
    filename: str
    ext: str
    data: bytes


def allowed_extensions(category: Category, modality: Modality | None) -> set[str]:
    key = (category, modality if category == Category.IMAGING else None)
    if key not in ALLOWED:
        raise PipelineError("Please select an imaging modality before uploading.", "modality_required")
    return ALLOWED[key]


def _looks_like_dicom(data: bytes) -> bool:
    return len(data) > 132 and data[128:132] == b"DICM"


def validate_uploads(
    category: Category, modality: Modality | None, files: list[UploadedFile], max_mb: int
) -> None:
    if category == Category.IMAGING and modality is None:
        raise PipelineError("Imaging requires selecting Ultrasound, CT Scan, or MRI Scan first.", "modality_required")
    if category != Category.IMAGING and modality is not None:
        raise PipelineError("A modality can only be chosen for the Imaging category.", "invalid_selection")
    if not files:
        raise PipelineError("No file uploaded.", "no_file")

    allowed = allowed_extensions(category, modality)
    label = modality.value if modality else category.value

    multi_ok = category == Category.IMAGING and modality in (Modality.CT, Modality.MRI)
    if len(files) > 1 and not multi_ok:
        raise PipelineError("Please upload a single file for this category.", "too_many_files")
    if len(files) > 1 and any(f.ext != ".dcm" for f in files):
        raise PipelineError("Multiple files are only accepted as a DICOM (.dcm) series.", "mixed_series")

    for f in files:
        if f.ext not in allowed:
            raise PipelineError(
                f"'{f.filename}' is not allowed for {label.replace('_', ' ')}. "
                f"Allowed types: {', '.join(sorted(allowed))}.",
                "type_mismatch",
            )
        if len(f.data) == 0:
            raise PipelineError(f"'{f.filename}' is empty.", "empty_file")
        if len(f.data) > max_mb * 1024 * 1024:
            raise PipelineError(f"'{f.filename}' exceeds the {max_mb} MB limit.", "too_large")
        if f.ext == ".dcm":
            if not _looks_like_dicom(f.data):
                raise PipelineError(f"'{f.filename}' is not a valid DICOM file.", "content_mismatch")
        elif not any(f.data.startswith(sig) for sig in _SIGNATURES.get(f.ext, [b""])):
            raise PipelineError(
                f"'{f.filename}' content does not match its '{f.ext}' extension.", "content_mismatch"
            )
        if f.ext == ".zip":
            try:
                with zipfile.ZipFile(BytesIO(f.data)) as z:
                    if not any(n.lower().endswith(".dcm") or "." not in Path(n).name for n in z.namelist()):
                        raise PipelineError("The ZIP archive contains no DICOM files.", "content_mismatch")
            except zipfile.BadZipFile as exc:
                raise PipelineError("The ZIP archive is corrupted.", "content_mismatch") from exc


def ext_of(filename: str) -> str:
    return Path(filename or "").suffix.lower()
