"""Downloadable PDF report (ReportLab)."""

from __future__ import annotations

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FLAG_COLORS = {
    "LOW": colors.HexColor("#1d4ed8"),
    "WITHIN": colors.HexColor("#15803d"),
    "HIGH": colors.HexColor("#b91c1c"),
}
GREY = colors.HexColor("#6b7280")


def _p(text, style):
    from xml.sax.saxutils import escape

    return Paragraph(escape(str(text)), style)


PIPELINE_LABEL = {"blood_test": "Pipeline 1 · Blood Test", "lft": "Pipeline 2 · Liver Function Test",
                  "ultrasound": "Pipeline 3 · Ultrasound", "ct": "Pipeline 4 · CT Scan",
                  "mri": "Pipeline 5 · MRI Scan"}


def build_pdf(analysis: dict, user: dict, highlight_png: bytes | None = None) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title="MediScan AI Report", author="MediScan AI")
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Title"], fontSize=18, spaceAfter=2)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12.5, spaceBefore=10, spaceAfter=4,
                        textColor=colors.HexColor("#0f4c5c"))
    body = ParagraphStyle("body", parent=ss["BodyText"], fontSize=9.5, leading=13)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=10.5, textColor=GREY)
    cell = ParagraphStyle("cell", parent=body, fontSize=8.5, leading=10.5)
    warn = ParagraphStyle("warn", parent=body, textColor=colors.HexColor("#92400e"))
    disc = ParagraphStyle("disc", parent=body, fontSize=9, alignment=TA_CENTER,
                          textColor=colors.HexColor("#7f1d1d"), backColor=colors.HexColor("#fef2f2"),
                          borderPadding=6, borderColor=colors.HexColor("#fecaca"), borderWidth=0.6)

    kind = analysis.get("modality") if analysis["category"] == "imaging" else analysis["category"]
    cat = PIPELINE_LABEL.get(kind, analysis["category"])
    story = [
        _p("MediScan AI — Analysis Report", h1),
        _p(f"Category: {cat}   |   Analysis ID: {analysis['id'][:12]}   |   "
           f"Generated for: {user.get('name', '')}   |   Date: {analysis['created_at'][:19].replace('T', ' ')} UTC",
           small),
        Spacer(1, 6),
        _p(analysis["disclaimer"], disc),
    ]

    lab = analysis.get("lab")
    if lab:
        story += [_p("Rule-based lab results", h2),
                  _p(f"Extraction: {lab['extraction_method']}  ·  Pages: {lab['pages']}"
                     + (f"  ·  Report date: {lab['report_date']}" if lab.get("report_date") else ""), small)]
        rows = [["Test", "Value", "Unit", "Reference", "Source", "Flag"]]
        styles = []
        for i, r in enumerate(lab["results"], start=1):
            lo, hi = r.get("reference_low"), r.get("reference_high")
            if lo is not None and hi is not None:
                ref = f"{lo:g}–{hi:g}"
            elif hi is not None:
                ref = f"up to {hi:g}"
            elif lo is not None:
                ref = f"{lo:g} or more"
            else:
                ref = ""
            val = r.get("value") if r.get("value") is not None else (r.get("raw_value") or "—")
            rows.append([_p(r["name"], cell), str(val), r.get("unit") or r.get("raw_unit") or "",
                         ref, r.get("reference_source", ""), r["flag"]])
            styles.append(("TEXTCOLOR", (5, i), (5, i), FLAG_COLORS.get(r["flag"], GREY)))
        t = Table(rows, colWidths=[52 * mm, 20 * mm, 22 * mm, 30 * mm, 18 * mm, 34 * mm], repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f4c5c")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("FONTNAME", (5, 1), (5, -1), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d1d5db")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            *styles,
        ]))
        story.append(t)
        notes = [f"{r['name']}: {n}" for r in lab["results"] for n in r.get("notes", [])]
        notes += [f"{r['name']}: {r['conversion_note']}" for r in lab["results"] if r.get("conversion_note")]
        if notes:
            story.append(Spacer(1, 4))
            story += [_p("• " + n, small) for n in notes]

    img = analysis.get("imaging")
    if img:
        story += [_p("Imaging model output (" + img["modality"].upper() + ")", h2),
                  _p(f"Model: {img['model_name']}  ·  Status: {img['model_status']}", small),
                  _p(f"Predicted class: {img['predicted_class']}   |   Confidence: {img['confidence']:.0%} "
                     f"(threshold {img['confidence_threshold']:.0%})", body),
                  _p("Probabilities: " + ", ".join(f"{k}: {v:.1%}" for k, v in img["probabilities"].items()), small),
                  _p("Preprocessing: " + " > ".join(img["preprocessing"]), small)]
        hl = img.get("highlight")
        if hl and highlight_png:
            width = 150 * mm
            story += [Spacer(1, 4), _p("Visual highlight (analysed slice | occlusion-sensitivity overlay)", body),
                      Image(BytesIO(highlight_png), width=width, height=width * 384 / 776),
                      _p(hl["note"], small)]
        story += [_p("Warning: " + w, warn) for w in img.get("warnings", [])]

    rf = analysis.get("rf_prediction")
    if rf:
        story.append(_p("Experimental structured-marker model (Random Forest)", h2))
        if rf.get("available"):
            story += [_p(f"Dataset label: {rf['target_label']}", small),
                      _p(f"Probability: {rf['probability']:.0%}   |   Tree vote share: {rf['vote_share']:.0%}", body)]
            story += [_p("Warning: " + w, warn) for w in rf.get("warnings", [])]
        else:
            story.append(_p(f"Not run: {rf.get('reason')}", body))

    exp = analysis.get("explanation") or {}
    story += [_p("Plain-language explanation", h2),
              _p(f"Source: {exp.get('source', '')}" + (f" ({exp['model']})" if exp.get("model") else ""), small),
              _p(exp.get("summary", ""), body)]
    for it in exp.get("items", []):
        story.append(_p(f"{it['name']} [{it.get('flag', '')}]: {it['text']}", body))
    for k in ("imaging_note", "ml_note"):
        if exp.get(k):
            story.append(_p(exp[k], body))

    if analysis.get("warnings"):
        story.append(_p("Warnings", h2))
        story += [_p("Warning: " + w, warn) for w in analysis["warnings"]]

    story += [Spacer(1, 10), _p(analysis["disclaimer"], disc)]
    doc.build(story)
    return buf.getvalue()
