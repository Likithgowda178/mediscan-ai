"""Document text extraction with positions (for evidence highlighting).

* Digital PDFs  -> PyMuPDF word boxes (exact, no OCR).
* Scanned PDFs  -> page rendered to an image -> OCR.
* JPG/PNG       -> OCR (RapidOCR).

Every row carries its page number, bounding box and OCR confidence. Bounding boxes
are expressed in the pixel frame of the "evidence image" for that page (PDF pages
are rendered at EVIDENCE_ZOOM; images use their own pixels), so the frontend can
overlay them directly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import cv2
import numpy as np

from app.services.errors import PipelineError

EVIDENCE_ZOOM = 2.0
EVIDENCE_MAX_SIDE = 2200


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float = 1.0  # 0..1
    drop: float = 0.0  # pixels this word sits lower than the start of its line, in a tilted photo

    @property
    def line_y(self) -> float:
        return (self.y0 + self.y1) / 2 - self.drop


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
    words.sort(key=lambda w: w.line_y)

    rows: list[list[Word]] = []
    centres: list[float] = []
    for w in words:
        yc = w.line_y
        if rows and abs(yc - centres[-1]) <= tol:
            rows[-1].append(w)
            centres[-1] = sum(x.line_y for x in rows[-1]) / len(rows[-1])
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


# --------------------------------------------------------------------- OCR
@lru_cache
def _ocr():
    """RapidOCR runs from its Python package alone, so there is no separate program to install."""
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.use_cls": False,   # reports are upright; turning lines around misreads "g/dL"
                            "Global.log_level": "warning"})


def _line_drops(boxes: np.ndarray) -> np.ndarray:
    """How far each text box has dropped below the start of its line.

    In a tilted photo a value on the right sits level with the test in the next row, so without this it
    would be given to the wrong test. The slope may change down the page (a photo taken at an angle).
    """
    centre = boxes.mean(axis=1)
    along = boxes[:, 1] - boxes[:, 0]                     # top left corner -> top right corner
    height = np.linalg.norm(boxes[:, 3] - boxes[:, 0], axis=1)
    wide = along[:, 0] > 4 * height                       # short words are too small to show a slope
    if wide.sum() < 3:
        return np.zeros(len(boxes))
    slope = along[wide, 1] / along[wide, 0]
    steady = np.abs(slope - np.median(slope)) < 0.03
    change, start = np.polyfit(centre[wide][steady, 1], slope[steady], 1, w=along[wide][steady, 0])
    return (start + change * centre[:, 1]) * centre[:, 0]


def ocr_image(img_bgr: np.ndarray, page: int) -> list[Row]:
    found = _ocr()(img_bgr)
    if found.boxes is None:
        return []
    words = [Word(text, *map(float, box.min(axis=0)), *map(float, box.max(axis=0)), float(score), float(drop))
             for box, text, score, drop in zip(found.boxes, found.txts, found.scores, _line_drops(found.boxes))]
    return group_rows(words, page)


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
            rows.extend(ocr_image(_pdf_page_image(page), pno))
            methods.add("ocr")
            warnings.append(f"Page {pno} is a picture, so it was read with OCR. Compare its values with the original.")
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
    rows = ocr_image(img, 1)
    return ExtractedDocument(
        method="ocr", pages=1, rows=rows, full_text="\n".join(r.text for r in rows),
        warnings=["This picture was read with OCR. Compare the values with the original."],
    )


def extract_document(data: bytes, ext: str) -> ExtractedDocument:
    if ext == ".pdf":
        return extract_pdf(data)
    return extract_image(data)


def _pdf_page_image(page) -> np.ndarray:
    import pymupdf

    pix = page.get_pixmap(matrix=pymupdf.Matrix(EVIDENCE_ZOOM, EVIDENCE_ZOOM))
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
    return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)


def render_evidence_page(data: bytes, ext: str, page: int) -> tuple[bytes, int]:
    """One page as a JPEG that is quick to load, and the page's full width (bounding boxes use that size)."""
    if ext == ".pdf":
        import pymupdf

        doc = pymupdf.open(stream=data, filetype="pdf")
        if not 1 <= page <= doc.page_count:
            raise PipelineError("Page out of range.", "bad_page")
        img = _pdf_page_image(doc[page - 1])
        doc.close()
    else:
        img = decode_image(data)
    height, width = img.shape[:2]
    if max(height, width) > EVIDENCE_MAX_SIDE:
        scale = EVIDENCE_MAX_SIDE / max(height, width)
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes(), width
