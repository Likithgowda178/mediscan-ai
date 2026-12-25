"""Document text extraction with positions (for evidence highlighting).

* Digital PDFs  -> PyMuPDF word boxes (exact, no OCR).
* Scanned PDFs  -> page rendered to an image -> OCR.
* JPG/PNG       -> OCR (EasyOCR or Tesseract, configurable).

Every row carries its page number, bounding box and OCR confidence. Bounding boxes
are expressed in the pixel frame of the "evidence image" for that page (PDF pages
are rendered at EVIDENCE_ZOOM; images use their own pixels), so the frontend can
overlay them directly.
"""

from __future__ import annotations

import importlib.util
import logging
from dataclasses import dataclass, field
from functools import lru_cache

import cv2
import numpy as np

from app.core.config import get_settings
from app.services.errors import PipelineError

log = logging.getLogger(__name__)

EVIDENCE_ZOOM = 2.0


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float = 1.0  # 0..1


@dataclass
class Row:
    text: str
    page: int
    bbox: list[float]
    conf: float
    words: list[Word] = field(default_factory=list)


@dataclass
class ExtractedDocument:
    method: str
    pages: int
    rows: list[Row]
    full_text: str
    warnings: list[str] = field(default_factory=list)


# --------------------------------------------------------------------- row grouping
def group_rows(words: list[Word], page: int) -> list[Row]:
    """Cluster words into visual rows by vertical centre, then order left->right.

    Works across table columns, which PyMuPDF/OCR often split into separate blocks.
    """
    words = [w for w in words if w.text.strip()]
    if not words:
        return []
    heights = sorted(w.y1 - w.y0 for w in words)
    tol = max(heights[len(heights) // 2] * 0.55, 2.0)
    words.sort(key=lambda w: (w.y0 + w.y1) / 2)

    rows: list[list[Word]] = []
    centres: list[float] = []
    for w in words:
        yc = (w.y0 + w.y1) / 2
        if rows and abs(yc - centres[-1]) <= tol:
            rows[-1].append(w)
            centres[-1] = sum((x.y0 + x.y1) / 2 for x in rows[-1]) / len(rows[-1])
        else:
            rows.append([w])
            centres.append(yc)

    out = []
    for ws in rows:
        ws.sort(key=lambda w: w.x0)
        out.append(
            Row(
                text=" ".join(w.text for w in ws),
                page=page,
                bbox=[
                    round(min(w.x0 for w in ws), 1),
                    round(min(w.y0 for w in ws), 1),
                    round(max(w.x1 for w in ws), 1),
                    round(max(w.y1 for w in ws), 1),
                ],
                conf=round(min(w.conf for w in ws), 3),
                words=ws,
            )
        )
    return out


# --------------------------------------------------------------------- OCR engines
@lru_cache
def _easyocr_reader():
    import easyocr  # optional dependency

    return easyocr.Reader(["en"], gpu=False, verbose=False)


@lru_cache
def available_ocr_engines() -> tuple[str, ...]:
    """Checked once per run, because the check starts the Tesseract program."""
    engines = []
    if importlib.util.find_spec("easyocr"):
        engines.append("easyocr")
    try:
        import pytesseract

        if cmd := get_settings().tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = cmd
        pytesseract.get_tesseract_version()
        engines.append("tesseract")
    except Exception:
        log.info("Tesseract is not available")
    return tuple(engines)


def _choose_engine() -> str:
    pref = get_settings().ocr_engine.lower()
    avail = available_ocr_engines()
    if pref in avail:
        return pref
    if pref != "auto":
        log.warning("OCR engine %s not available; falling back to %s", pref, avail)
    if avail:
        return avail[0]
    raise PipelineError(
        "This report needs OCR (it is a scanned PDF or an image), but no OCR engine is installed. "
        "Install Tesseract (see README) or EasyOCR, or upload a digital (text-based) PDF.",
        "ocr_unavailable",
    )


def preprocess_for_ocr(img_bgr: np.ndarray) -> tuple[np.ndarray, float]:
    """Grayscale, upscale small scans, denoise, deskew-free Otsu binarization."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY) if img_bgr.ndim == 3 else img_bgr
    scale = 1.0
    if gray.shape[1] < 1600:
        scale = 1600 / gray.shape[1]
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.medianBlur(gray, 3)
    _, binar = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return binar, scale


def ocr_image(img_bgr: np.ndarray, page: int) -> tuple[list[Row], str]:
    engine = _choose_engine()
    proc, scale = preprocess_for_ocr(img_bgr)
    words: list[Word] = []
    if engine == "easyocr":
        for box, text, conf in _easyocr_reader().readtext(proc):
            xs = [p[0] / scale for p in box]
            ys = [p[1] / scale for p in box]
            words.append(Word(text, min(xs), min(ys), max(xs), max(ys), float(conf)))
    else:
        import pytesseract

        d = pytesseract.image_to_data(proc, output_type=pytesseract.Output.DICT, config="--psm 6")
        for i, text in enumerate(d["text"]):
            conf = float(d["conf"][i])
            if not text.strip() or conf < 0:
                continue
            x, y, w, h = (d[k][i] / scale for k in ("left", "top", "width", "height"))
            words.append(Word(text, x, y, x + w, y + h, conf / 100.0))
    return group_rows(words, page), engine


# --------------------------------------------------------------------- entry points
def decode_image(data: bytes) -> np.ndarray:
    arr = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise PipelineError("The image could not be decoded. Is the file corrupted?", "bad_image")
    return img


def _horizontal_words(page) -> list[tuple]:
    """(x0, y0, x1, y1, word, ...) without vertical margin text, which would mix into the table rows."""
    import pymupdf

    vertical = [pymupdf.Rect(line["bbox"]) for block in page.get_text("dict", flags=0)["blocks"]
                for line in block.get("lines", []) if abs(line["dir"][0]) < 0.1]
    return [w for w in page.get_text("words") if not any(pymupdf.Rect(w[:4]) in v for v in vertical)]


def extract_pdf(data: bytes) -> ExtractedDocument:
    import pymupdf

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PipelineError("The PDF could not be opened. Is it corrupted or password-protected?", "bad_pdf") from exc
    if doc.needs_pass:
        raise PipelineError("Password-protected PDFs are not supported.", "bad_pdf")

    rows: list[Row] = []
    methods: set[str] = set()
    warnings: list[str] = []
    for pno, page in enumerate(doc, start=1):
        raw = _horizontal_words(page)
        if len(raw) >= 5:
            z = EVIDENCE_ZOOM
            words = [Word(w[4], w[0] * z, w[1] * z, w[2] * z, w[3] * z, 1.0) for w in raw]
            rows.extend(group_rows(words, pno))
            methods.add("pymupdf")
        else:
            pix = page.get_pixmap(matrix=pymupdf.Matrix(EVIDENCE_ZOOM, EVIDENCE_ZOOM))
            img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
            img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR if pix.n == 3 else cv2.COLOR_RGBA2BGR)
            page_rows, engine = ocr_image(img, pno)
            rows.extend(page_rows)
            methods.add(engine)
            warnings.append(f"Page {pno} had no text layer and was read with OCR ({engine}).")
    pages = doc.page_count
    doc.close()
    return ExtractedDocument(
        method="+".join(sorted(methods)) or "none",
        pages=pages,
        rows=rows,
        full_text="\n".join(r.text for r in rows),
        warnings=warnings,
    )


def extract_image(data: bytes) -> ExtractedDocument:
    img = decode_image(data)
    rows, engine = ocr_image(img, 1)
    return ExtractedDocument(
        method=engine, pages=1, rows=rows, full_text="\n".join(r.text for r in rows),
        warnings=["Image report read with OCR; verify values against the original."],
    )


def extract_document(data: bytes, ext: str) -> ExtractedDocument:
    if ext == ".pdf":
        return extract_pdf(data)
    return extract_image(data)


def render_evidence_page(data: bytes, ext: str, page: int) -> bytes:
    """PNG of one page in the same pixel frame as the stored bounding boxes."""
    if ext == ".pdf":
        import pymupdf

        doc = pymupdf.open(stream=data, filetype="pdf")
        if not 1 <= page <= doc.page_count:
            raise PipelineError("Page out of range.", "bad_page")
        pix = doc[page - 1].get_pixmap(matrix=pymupdf.Matrix(EVIDENCE_ZOOM, EVIDENCE_ZOOM))
        png = pix.tobytes("png")
        doc.close()
        return png
    img = decode_image(data)
    ok, buf = cv2.imencode(".png", img)
    return buf.tobytes()
