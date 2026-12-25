"""Downloadable PDF report (ReportLab), built from one short function per section."""

from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HEX = colors.HexColor
FLAG_COLORS = {"LOW": HEX("#1d4ed8"), "WITHIN": HEX("#15803d"), "HIGH": HEX("#b91c1c")}
GREY, TEAL = HEX("#6b7280"), HEX("#0f4c5c")

_base = getSampleStyleSheet()
H1 = ParagraphStyle("h1", parent=_base["Title"], fontSize=18, spaceAfter=2)
H2 = ParagraphStyle("h2", parent=_base["Heading2"], fontSize=12.5, spaceBefore=10, spaceAfter=4, textColor=TEAL)
BODY = ParagraphStyle("body", parent=_base["BodyText"], fontSize=9.5, leading=13)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10.5, textColor=GREY)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=8.5, leading=10.5)
WARN = ParagraphStyle("warn", parent=BODY, textColor=HEX("#92400e"))
DISCLAIMER = ParagraphStyle("disc", parent=BODY, fontSize=9, alignment=TA_CENTER, textColor=HEX("#7f1d1d"),
                            backColor=HEX("#fef2f2"), borderPadding=6, borderColor=HEX("#fecaca"), borderWidth=0.6)

PIPELINE_LABEL = {"blood_test": "Pipeline 1 · Blood Test", "lft": "Pipeline 2 · Liver Function Test",
                  "ultrasound": "Pipeline 3 · Ultrasound", "ct": "Pipeline 4 · CT Scan",
                  "mri": "Pipeline 5 · MRI Scan"}


def _p(text, style) -> Paragraph:
    return Paragraph(escape(str(text)), style)


def _warnings(items: list[str]) -> list:
    return [_p("Warning: " + w, WARN) for w in items]


def _header(a: dict, user: dict) -> list:
    kind = PIPELINE_LABEL.get(a.get("modality") or a["category"], a["category"])
    return [
        _p("MediScan AI — Analysis Report", H1),
        _p(f"Category: {kind}   |   Analysis ID: {a['id'][:12]}   |   "
           f"Generated for: {user.get('name', '')}   |   Date: {a['created_at'][:19].replace('T', ' ')} UTC", SMALL),
        Spacer(1, 6),
        _p(a["disclaimer"], DISCLAIMER),
    ]


def _range_text(lo: float | None, hi: float | None) -> str:
    if lo is None and hi is None:
        return ""
    if lo is None:
        return f"up to {hi:g}"
    return f"{lo:g} or more" if hi is None else f"{lo:g}–{hi:g}"


def _lab_section(lab: dict) -> list:
    results = lab["results"]
    date = f"  ·  Report date: {lab['report_date']}" if lab.get("report_date") else ""
    rows = [["Test", "Value", "Unit", "Reference", "Source", "Flag"]]
    rows += [[_p(r["name"], CELL), str(r["raw_value"] or "—" if r["value"] is None else r["value"]),
              r["unit"] or r["raw_unit"] or "", _range_text(r["reference_low"], r["reference_high"]),
              r["reference_source"], r["flag"]] for r in results]
    table = Table(rows, colWidths=[w * mm for w in (52, 20, 22, 30, 18, 34)], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TEAL),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("FONTNAME", (5, 1), (5, -1), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.3, HEX("#d1d5db")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, HEX("#f8fafc")]),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        *[("TEXTCOLOR", (5, i), (5, i), FLAG_COLORS.get(r["flag"], GREY)) for i, r in enumerate(results, start=1)],
    ]))
    notes = [f"{r['name']}: {n}" for r in results for n in r["notes"]]
    notes += [f"{r['name']}: {r['conversion_note']}" for r in results if r["conversion_note"]]
    story = [_p("Rule-based lab results", H2),
             _p(f"Extraction: {lab['extraction_method']}  ·  Pages: {lab['pages']}{date}", SMALL), table]
    return story + [Spacer(1, 4), *[_p("• " + n, SMALL) for n in notes]] if notes else story


def _imaging_section(img: dict, highlight_png: bytes | None) -> list:
    story = [
        _p("Imaging model output (" + img["modality"].upper() + ")", H2),
        _p(f"Model: {img['model_name']}  ·  Status: {img['model_status']}", SMALL),
        _p(f"Predicted class: {img['predicted_class']}   |   Confidence: {img['confidence']:.0%} "
           f"(threshold {img['confidence_threshold']:.0%})", BODY),
        _p("Probabilities: " + ", ".join(f"{k}: {v:.1%}" for k, v in img["probabilities"].items()), SMALL),
        _p("Preprocessing: " + " > ".join(img["preprocessing"]), SMALL),
    ]
    if img.get("highlight") and highlight_png:
        width = 150 * mm
        story += [Spacer(1, 4), _p("Visual highlight (analysed slice | occlusion-sensitivity overlay)", BODY),
                  Image(BytesIO(highlight_png), width=width, height=width * 384 / 776),
                  _p(img["highlight"]["note"], SMALL)]
    return story + _warnings(img["warnings"])


def _rf_section(rf: dict) -> list:
    title = _p("Experimental structured-marker model (Random Forest)", H2)
    if not rf["available"]:
        return [title, _p(f"Not run: {rf['reason']}", BODY)]
    return [title, _p(f"Dataset label: {rf['target_label']}", SMALL),
            _p(f"Probability: {rf['probability']:.0%}   |   Tree vote share: {rf['vote_share']:.0%}", BODY),
            *_warnings(rf["warnings"])]


def _explanation_section(exp: dict) -> list:
    model = f" ({exp['model']})" if exp.get("model") else ""
    texts = [exp["summary"], *[f"{it['name']} [{it['flag']}]: {it['text']}" for it in exp["items"]],
             exp.get("imaging_note"), exp.get("ml_note")]
    return [_p("Plain-language explanation", H2), _p(f"Source: {exp['source']}{model}", SMALL),
            *[_p(t, BODY) for t in texts if t]]


def build_pdf(analysis: dict, user: dict, highlight_png: bytes | None = None) -> bytes:
    story = _header(analysis, user)
    if analysis.get("lab"):
        story += _lab_section(analysis["lab"])
    if analysis.get("imaging"):
        story += _imaging_section(analysis["imaging"], highlight_png)
    if analysis.get("rf_prediction"):
        story += _rf_section(analysis["rf_prediction"])
    story += _explanation_section(analysis["explanation"])
    if analysis.get("warnings"):
        story += [_p("Warnings", H2), *_warnings(analysis["warnings"])]
    story += [Spacer(1, 10), _p(analysis["disclaimer"], DISCLAIMER)]

    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                      bottomMargin=14 * mm, title="MediScan AI Report", author="MediScan AI").build(story)
    return buf.getvalue()
