"""Modality-specific preprocessing for the imaging pipelines (3 Ultrasound, 4 CT, 5 MRI).

Each function returns a PreprocessedInput whose `slices` are float32 arrays in
[0, 1] of shape (INPUT_SIZE, INPUT_SIZE), plus a human-readable list of the steps
applied. The same functions are imported by ml_pipelines/imaging for training so
train-time and inference-time preprocessing are identical.
"""

from __future__ import annotations

import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from io import BytesIO
from typing import Any, BinaryIO, NamedTuple

import cv2
import numpy as np

from app.services.errors import PipelineError

INPUT_SIZE = 224
CT_WINDOW_LEVEL = 50     # HU — abdominal soft-tissue window
CT_WINDOW_WIDTH = 350    # HU -> displays [-125, 225]
CT_TARGET_SPACING_MM = 1.0
MAX_SLICES = 16
MAX_DICOM_FILES = 3000
MAX_DICOM_BYTES = 32 * 1024 * 1024   # one unzipped file; a normal CT slice is about 0.5 MB


@dataclass
class PreprocessedInput:
    slices: list[np.ndarray]
    steps: list[str]
    summary: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    hu_slices: list[np.ndarray] | None = None  # CT only (for baseline stats)


# ------------------------------------------------------------------ helpers
def decode_gray(data: bytes) -> np.ndarray:
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
    if img is None:
        raise PipelineError("The image could not be decoded. Is the file corrupted?", "bad_image")
    if (img > 200).mean() > 0.5 or img.std() < 1:  # scans are mostly dark; a page is mostly white
        raise PipelineError("This picture looks like a document or a blank image, not a scan. "
                            "Please check the file and the selected type.", "not_a_scan")
    return img


def to_unit_range(img: np.ndarray) -> np.ndarray:
    img = img.astype(np.float32)
    lo, hi = float(img.min()), float(img.max())
    if hi - lo < 1e-6:
        return np.zeros_like(img, dtype=np.float32)
    return (img - lo) / (hi - lo)


def resize_square(img: np.ndarray, size: int = INPUT_SIZE) -> np.ndarray:
    return cv2.resize(img, (size, size), interpolation=cv2.INTER_AREA)


def crop_scan_area(gray: np.ndarray) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """Crop the ultrasound fan/sector away from black borders, text and UI overlays."""
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, mask = cv2.threshold(blur, 12, 255, cv2.THRESH_BINARY)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    h, w = gray.shape
    if not contours:
        return gray, (0, 0, w, h)
    x, y, cw, ch = cv2.boundingRect(max(contours, key=cv2.contourArea))
    if cw * ch < 0.1 * w * h:  # implausibly small -> keep whole frame
        return gray, (0, 0, w, h)
    return gray[y:y + ch, x:x + cw], (x, y, cw, ch)


def evenly_sample(items: list, k: int = MAX_SLICES, central_fraction: float = 0.6) -> list:
    n = len(items)
    if n <= k:
        return items
    start = int(n * (1 - central_fraction) / 2)
    end = max(start + 1, int(n * (1 + central_fraction) / 2))
    idx = np.linspace(start, end - 1, num=min(k, end - start)).round().astype(int)
    return [items[i] for i in sorted(set(idx))]


# ------------------------------------------------------------------ DICOM
# DICOM Modality tag -> the option the user should have picked.
_DICOM_MODALITY_OPTION = {"CT": "CT Scan", "MR": "MRI Scan", "US": "Ultrasound"}


def check_dicom_modality(datasets, expected_tag: str) -> list[str]:
    """Selection-first: reject a series whose Modality tag names a different supported modality.

    A missing or unrelated tag (e.g. 'OT' secondary capture) cannot be verified, so it only warns.
    """
    tags = {str(getattr(d, "Modality", "") or "").upper() for d in datasets} - {""}
    if not tags or expected_tag in tags:
        return []
    known = sorted(t for t in tags if t in _DICOM_MODALITY_OPTION)
    if known:
        picked = _DICOM_MODALITY_OPTION[expected_tag]
        should = " / ".join(_DICOM_MODALITY_OPTION[t] for t in known)
        raise PipelineError(
            f"These DICOM files are tagged as {', '.join(known)} ({should}), but you selected {picked}. "
            f"Please go back and choose {should}. Files are never re-routed automatically.",
            "modality_mismatch",
        )
    return [f"DICOM Modality tag is {sorted(tags)}, not '{expected_tag}'; the modality could not be verified."]


class DicomSlice(NamedTuple):
    header: Any                        # pydicom dataset without its pixels
    open: Callable[[], BinaryIO]       # re-opens the file, to read the pixels later


def read_dicom_headers(files: list[tuple[str, bytes]]) -> list[DicomSlice]:
    """Read headers only. Pixels are decoded later, just for the slices that are analysed."""
    import pydicom

    sources: list[Callable[[], BinaryIO]] = []
    for name, data in files:
        if name.lower().endswith(".zip"):
            archive = zipfile.ZipFile(BytesIO(data))
            sources += [partial(archive.open, i) for i in archive.infolist()
                        if not i.is_dir() and i.file_size <= MAX_DICOM_BYTES]  # also stops ZIP bombs
        else:
            sources.append(partial(BytesIO, data))

    slices = []
    for source in sources[:MAX_DICOM_FILES]:
        try:
            with source() as fh:
                header = pydicom.dcmread(fh, stop_before_pixels=True)
        except Exception:  # not a DICOM file (DICOMDIR, notes, ...)
            continue
        if "Rows" in header:
            slices.append(DicomSlice(header, source))
    if not slices:
        raise PipelineError("No readable DICOM images were found in the upload.", "bad_dicom")
    return slices


def _slice_position(ds) -> float:
    ipp = getattr(ds, "ImagePositionPatient", None)
    if ipp is not None and len(ipp) == 3:
        return float(ipp[2])
    return float(getattr(ds, "InstanceNumber", 0) or 0)


def _pixels(item: DicomSlice) -> np.ndarray:
    import pydicom

    try:
        with item.open() as fh:
            arr = pydicom.dcmread(BytesIO(fh.read())).pixel_array.astype(np.float32)
    except Exception as exc:
        raise PipelineError(
            "DICOM pixel data could not be decoded (compressed transfer syntax not supported).",
            "bad_dicom",
        ) from exc
    if arr.ndim == 3:  # multi-frame -> take middle frame
        arr = arr[arr.shape[0] // 2]
    return arr


def _pixel_spacing(ds) -> tuple[float, float] | None:
    ps = getattr(ds, "PixelSpacing", None)
    if ps is not None and len(ps) == 2:
        return float(ps[0]), float(ps[1])
    return None


def ct_window(hu: np.ndarray, level: float = CT_WINDOW_LEVEL, width: float = CT_WINDOW_WIDTH) -> np.ndarray:
    lo, hi = level - width / 2, level + width / 2
    return ((np.clip(hu, lo, hi) - lo) / (hi - lo)).astype(np.float32)


def resample_to_spacing(img: np.ndarray, spacing: tuple[float, float] | None, target: float) -> np.ndarray:
    if not spacing:
        return img
    sy, sx = spacing
    new_h = max(1, int(round(img.shape[0] * sy / target)))
    new_w = max(1, int(round(img.shape[1] * sx / target)))
    return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_LINEAR)


# ------------------------------------------------------------------ modalities
def preprocess_ultrasound(data: bytes) -> PreprocessedInput:
    gray = decode_gray(data)
    cropped, box = crop_scan_area(gray)
    norm = to_unit_range(resize_square(cropped))
    return PreprocessedInput(
        slices=[norm],
        steps=[
            "Decoded B-mode image",
            "Converted to grayscale",
            f"Cropped scan area (x={box[0]}, y={box[1]}, w={box[2]}, h={box[3]})",
            f"Resized to {INPUT_SIZE}x{INPUT_SIZE}",
            "Normalized intensities to [0, 1]",
        ],
        summary={"original_size": [int(gray.shape[1]), int(gray.shape[0])], "frames": 1},
    )


def preprocess_ct(files: list[tuple[str, bytes]]) -> PreprocessedInput:
    if all(n.lower().endswith((".png", ".jpg", ".jpeg")) for n, _ in files):
        gray = decode_gray(files[0][1])
        return PreprocessedInput(
            slices=[to_unit_range(resize_square(gray))],
            steps=["Decoded single CT slice image", "Converted to grayscale",
                   f"Resized to {INPUT_SIZE}x{INPUT_SIZE}", "Normalized intensities to [0, 1]"],
            summary={"input": "image", "slices_total": 1, "slices_analyzed": 1},
            warnings=["Non-DICOM CT image: Hounsfield-unit windowing and spacing resampling were "
                      "not possible (no HU calibration or pixel spacing). Results are less reliable."],
        )

    series = read_dicom_headers(files)
    warnings = check_dicom_modality([s.header for s in series], "CT")
    series.sort(key=lambda s: _slice_position(s.header))
    sampled = evenly_sample(series)

    slices, hu_slices = [], []
    spacing = _pixel_spacing(sampled[0].header)
    for item in sampled:
        slope = float(getattr(item.header, "RescaleSlope", 1) or 1)
        intercept = float(getattr(item.header, "RescaleIntercept", 0) or 0)
        hu = _pixels(item) * slope + intercept
        hu = resample_to_spacing(hu, _pixel_spacing(item.header), CT_TARGET_SPACING_MM)
        hu_slices.append(hu)
        slices.append(resize_square(ct_window(hu)))
    return PreprocessedInput(
        slices=slices,
        hu_slices=hu_slices,
        steps=[
            f"Read {len(series)} DICOM slice(s); sorted by slice position",
            f"Sampled {len(sampled)} slice(s) from the central 60% of the series",
            "Converted pixels to Hounsfield units (RescaleSlope/Intercept)",
            f"Resampled in-plane to {CT_TARGET_SPACING_MM} mm spacing"
            + ("" if spacing else " (skipped: no PixelSpacing tag)"),
            f"Applied HU window L={CT_WINDOW_LEVEL} / W={CT_WINDOW_WIDTH}",
            f"Resized to {INPUT_SIZE}x{INPUT_SIZE} and normalized to [0, 1]",
        ],
        summary={"input": "dicom", "slices_total": len(series), "slices_analyzed": len(sampled),
                 "pixel_spacing_mm": list(spacing) if spacing else None},
        warnings=warnings,
    )


def _infer_sequence(ds) -> str | None:
    text = " ".join(str(getattr(ds, t, "")) for t in ("SeriesDescription", "SequenceName", "ProtocolName")).upper()
    if "T2" in text:
        return "T2"
    if "T1" in text:
        return "T1"
    try:
        tr, te = float(ds.RepetitionTime), float(ds.EchoTime)
        if tr < 1000 and te < 30:
            return "T1"
        if tr > 2000 and te > 60:
            return "T2"
    except (AttributeError, TypeError, ValueError):
        pass
    return None


def mri_normalize(img: np.ndarray) -> np.ndarray:
    """Percentile clip (1-99) + z-score, then rescale to [0, 1]."""
    lo, hi = np.percentile(img, [1, 99])
    img = np.clip(img, lo, hi)
    std = float(img.std())
    img = (img - img.mean()) / (std if std > 1e-6 else 1.0)
    return to_unit_range(img)


def preprocess_mri(files: list[tuple[str, bytes]], requested_sequence: str | None) -> PreprocessedInput:
    req = (requested_sequence or "auto").upper()
    if all(n.lower().endswith((".png", ".jpg", ".jpeg")) for n, _ in files):
        gray = decode_gray(files[0][1]).astype(np.float32)
        return PreprocessedInput(
            slices=[resize_square(mri_normalize(gray))],
            steps=["Decoded single MRI slice image", "Converted to grayscale",
                   "Percentile clipping (1-99) + z-score intensity normalization",
                   f"Resized to {INPUT_SIZE}x{INPUT_SIZE}, rescaled to [0, 1]"],
            summary={"input": "image", "sequence": req if req != "AUTO" else "unknown",
                     "slices_total": 1, "slices_analyzed": 1},
            warnings=["Non-DICOM MRI image: sequence could not be verified from metadata."],
        )

    images = read_dicom_headers(files)
    warnings = check_dicom_modality([i.header for i in images], "MR")

    series: dict[str, list[DicomSlice]] = {}
    for item in images:
        series.setdefault(str(getattr(item.header, "SeriesInstanceUID", "single")), []).append(item)
    seqs = {uid: _infer_sequence(items[0].header) for uid, items in series.items()}

    chosen_uid = None
    if req in ("T1", "T2"):
        chosen_uid = next((u for u, s in seqs.items() if s == req), None)
        if chosen_uid is None:
            warnings.append(f"No {req} series found in the upload (found: "
                            f"{sorted({str(s) for s in seqs.values()})}). Using the largest series.")
    if chosen_uid is None:
        chosen_uid = max(series, key=lambda u: len(series[u]))
    chosen = sorted(series[chosen_uid], key=lambda s: _slice_position(s.header))
    seq = seqs[chosen_uid] or "unknown"
    sampled = evenly_sample(chosen)
    slices = [resize_square(mri_normalize(_pixels(item))) for item in sampled]
    return PreprocessedInput(
        slices=slices,
        steps=[
            f"Read {len(images)} DICOM image(s) in {len(series)} series",
            f"Sequence selection: requested {req}, selected series with sequence {seq}",
            f"Sampled {len(sampled)} slice(s) from the central 60% of the series",
            "Percentile clipping (1-99) + z-score intensity normalization per slice",
            f"Resized to {INPUT_SIZE}x{INPUT_SIZE}, rescaled to [0, 1]",
        ],
        summary={"input": "dicom", "series_found": len(series), "sequence": seq,
                 "slices_total": len(chosen), "slices_analyzed": len(sampled)},
        warnings=warnings,
    )
