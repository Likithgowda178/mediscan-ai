"""Downloadable PDF report (ReportLab), built from one short function per section."""

from __future__ import annotations

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HEX = colors.HexColor
INK, QUIET, LINE, MARK = HEX("#33245c"), HEX("#665d80"), HEX("#dedaea"), HEX("#ffdd4a")   # same as the web pages
FLAGS = {"LOW": ("Low", HEX("#1364ad")), "WITHIN": ("Within range", HEX("#1d7a4c")), "HIGH": ("High", HEX("#b8321f")),
         "MISSING": ("Not in the report", QUIET), "UNREADABLE": ("Could not be read", QUIET),
         "UNSUPPORTED_UNIT": ("Unknown unit", QUIET), "NO_REFERENCE": ("No range to compare", QUIET)}
TITLES = {"blood_test": "Blood test", "lft": "Liver function test", "ultrasound": "Ultrasound",
          "ct": "CT scan", "mri": "MRI scan"}

_base = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=_base["BodyText"], fontSize=9.5, leading=13, textColor=INK)
BRAND = ParagraphStyle("brand", parent=BODY, fontName="Helvetica-Bold", fontSize=10)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=20, leading=25, spaceBefore=8, spaceAfter=0)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=12.5, leading=16, spaceBefore=12,
                    spaceAfter=4, keepWithNext=True)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10.5, textColor=QUIET)
CELL = ParagraphStyle("cell", parent=BODY, fontSize=9, leading=11, spaceBefore=0, spaceAfter=0)
DISCLAIMER = ParagraphStyle("disclaimer", parent=BODY, fontSize=9, leading=12, borderPadding=7, borderColor=LINE,
                            borderWidth=0.8, leftIndent=7, rightIndent=7, spaceBefore=14, spaceAfter=10)


def _p(text, style) -> Paragraph:
    return Paragraph(escape(str(text)), style)


def _warnings(items: list[str]) -> list:
    return [_p("Please note: " + w, BODY) for w in items]


def _header(a: dict, user: dict) -> list:
    brand = Table([[_p("MediScan AI", BRAND)]], colWidths=[27 * mm], hAlign="LEFT",
                  style=[("BACKGROUND", (0, 0), (-1, -1), MARK), ("TOPPADDING", (0, 0), (-1, -1), 1),
                         ("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("LEFTPADDING", (0, 0), (-1, -1), 4)])
    report_date = (a.get("lab") or {}).get("report_date")
    about = [f"For {user.get('name', '')}", f"made on {a['created_at'][:10]}",
             report_date and f"report dated {report_date}", f"analysis {a['id'][:8]}"]
    return [brand, _p(TITLES[a.get("modality") or a["category"]], H1), _p(", ".join(filter(None, about)), SMALL),
            _p(a["disclaimer"], DISCLAIMER)]


def _range_text(lo: float | None, hi: float | None) -> str:
    if lo is None and hi is None:
        return ""
    if lo is None:
        return f"up to {hi:g}"
    return f"{lo:g} or more" if hi is None else f"{lo:g}–{hi:g}"


def _lab_section(lab: dict) -> list:
    results = lab["results"]
    rows = [[_p(t, SMALL) for t in ("Test", "Your value", "Range", "Range from", "Result")]]
    for r in results:
        value = f"{r['raw_value'] or ''}" if r["value"] is None else f"{r['value']:g}"
        unit = "" if r["unit"] == "ratio" else r["unit"] or r["raw_unit"] or ""
        source = {"report": "your report", "config": "MediScan default"}.get(r["reference_source"], "")
        rows.append([_p(r["name"], CELL), _p(f"{value} {unit}" if value else "", CELL),
                     _p(_range_text(r["reference_low"], r["reference_high"]), CELL), _p(source, CELL),
                     FLAGS[r["flag"]][0]])
    table = Table(rows, colWidths=[w * mm for w in (56, 34, 26, 28, 34)], repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, 0), 1, INK),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONT", (4, 1), (4, -1), "Helvetica-Bold", 9),
        *[("TEXTCOLOR", (4, i), (4, i), FLAGS[r["flag"]][1]) for i, r in enumerate(results, start=1)],
    ]))
    notes = [f"{r['name']}: {n}" for r in results for n in (*r["notes"], r["conversion_note"]) if n]
    return [_p("Your values", H2), table, Spacer(1, 4),
            _p("Each result comes from comparing the value with its range, using fixed rules.", SMALL),
            *[_p(n, SMALL) for n in notes]]


def _imaging_section(img: dict, note: str, highlight_png: bytes | None) -> list:
    demo = img["model_status"] == "demo_baseline"
    scores = ", ".join(f"{k.replace('_', ' ')} {v:.1%}" for k, v in img["probabilities"].items())
    story = [
        _p("What the demo formula answered" if demo else "What the model answered", H2),
        _p(f"{img['predicted_class'].replace('_', ' ').capitalize()}, {img['confidence']:.0%} confidence."
           + ("" if demo else f" It needs at least {img['confidence_threshold']:.0%}."), BODY),
        _p(note, BODY),
        _p(f"Scores: {scores}. Model: {img['model_name']}.", SMALL),
        _p("How the image was prepared: " + "; ".join(img["preprocessing"]) + ".", SMALL),
    ]
    if img.get("highlight") and highlight_png:
        width = 150 * mm
        story += [Spacer(1, 6), Image(BytesIO(highlight_png), width=width, height=width * 384 / 776, hAlign="LEFT"),
                  _p("Left: the analysed slice. Right: the same slice, coloured where the model reacted. "
                     + img["highlight"]["note"], SMALL)]
    return story + _warnings(img["warnings"])


def _rf_section(rf: dict, note: str) -> list:
    return [_p("Experimental pattern check (Random Forest)", H2), _p(note, BODY), *_warnings(rf["warnings"])]


def _explanation_section(exp: dict) -> list:
    source = f"Written by Gemini ({exp['model']}) and checked by the safety filter." if exp["source"] == "gemini" \
        else "MediScan's standard wording, made without AI."
    items = [Paragraph(f"<b>{escape(it['name'])}.</b> {escape(it['text'])}", BODY) for it in exp["items"]]
    return [_p("In plain words", H2), _p(exp["summary"], BODY), *items, _p(source, SMALL)]


def build_pdf(analysis: dict, user: dict, highlight_png: bytes | None = None) -> bytes:
    story, exp = _header(analysis, user), analysis["explanation"]
    if analysis.get("lab"):
        story += _lab_section(analysis["lab"])
    if analysis.get("imaging"):
        story += _imaging_section(analysis["imaging"], exp["imaging_note"], highlight_png)
    if analysis.get("rf_prediction"):
        story += _rf_section(analysis["rf_prediction"], exp["ml_note"])
    story += _explanation_section(exp)
    story += _warnings(analysis["warnings"])

    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm, topMargin=14 * mm,
                      bottomMargin=14 * mm, title="MediScan AI Report", author="MediScan AI").build(story)
    return buf.getvalue()
