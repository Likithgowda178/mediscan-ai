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

# What each kind of file starts with (position, bytes), so a renamed file is caught, not just a wrong extension.
# Picture types may be mixed up: a .jpg saved from a web page is often a PNG or WebP picture.
_PICTURE = [(0, b"\xff\xd8\xff"), (0, b"\x89PNG\r\n\x1a\n"), (8, b"WEBP")]
_SIGNATURES = {
    ".pdf": [(0, b"%PDF")],
    ".png": _PICTURE,
    ".jpg": _PICTURE,
    ".jpeg": _PICTURE,
    ".zip": [(0, b"PK\x03\x04")],
    ".dcm": [(128, b"DICM")],
}


@dataclass
class UploadedFile:
    filename: str
    ext: str
    data: bytes


def _zip_has_dicom(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(BytesIO(data)) as z:
            return any(Path(n).suffix.lower() in (".dcm", "") for n in z.namelist())
    except zipfile.BadZipFile as exc:
        raise PipelineError("The ZIP archive is corrupted.", "content_mismatch") from exc


def _check_file(f: UploadedFile, allowed: set[str], label: str, max_mb: int) -> None:
    if f.ext not in allowed:
        raise PipelineError(f"'{f.filename}' is not allowed for {label}. "
                            f"Allowed types: {', '.join(sorted(allowed))}.", "type_mismatch")
    if not f.data:
        raise PipelineError(f"'{f.filename}' is empty.", "empty_file")
    if len(f.data) > max_mb * 1024 * 1024:
        raise PipelineError(f"'{f.filename}' exceeds the {max_mb} MB limit.", "too_large")
    if not any(f.data.startswith(signature, position) for position, signature in _SIGNATURES[f.ext]):
        raise PipelineError(f"'{f.filename}' content does not match its '{f.ext}' extension.", "content_mismatch")
    if f.ext == ".zip" and not _zip_has_dicom(f.data):
        raise PipelineError("The ZIP archive contains no DICOM files.", "content_mismatch")


def validate_uploads(category: Category, modality: Modality | None, files: list[UploadedFile], max_mb: int) -> None:
    allowed = ALLOWED.get((category, modality))
    if allowed is None and category == Category.IMAGING:
        raise PipelineError("Imaging requires selecting Ultrasound, CT Scan, or MRI Scan first.", "modality_required")
    if allowed is None:
        raise PipelineError("A modality can only be chosen for the Imaging category.", "invalid_selection")
    if not files:
        raise PipelineError("No file uploaded.", "no_file")
    if len(files) > 1 and ".dcm" not in allowed:
        raise PipelineError("Please upload a single file for this category.", "too_many_files")
    if len(files) > 1 and any(f.ext != ".dcm" for f in files):
        raise PipelineError("Multiple files are only accepted as a DICOM (.dcm) series.", "mixed_series")
    for f in files:
        _check_file(f, allowed, (modality or category).value.replace("_", " "), max_mb)


def ext_of(filename: str) -> str:
    return Path(filename or "").suffix.lower()
