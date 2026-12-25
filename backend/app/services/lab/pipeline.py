"""Pipeline 1 (Blood Test) and Pipeline 2 (LFT).

Both share extraction code but use their own dedicated config (aliases, units,
default ranges), so Blood Test rules and LFT rules stay independent.
"""

from __future__ import annotations

from app.core.config import get_settings
from app.schemas.models import LabSection
from app.services.errors import PipelineError
from app.services.lab.extraction import extract_document
from app.services.lab.parser import find_report_date, parse_rows
from app.services.lab.rules import load_pipeline_config, summarize, validate_all


def run_lab_pipeline(pipeline: str, data: bytes, ext: str, sex: str | None) -> LabSection:
    if pipeline not in ("blood_test", "lft"):
        raise ValueError(pipeline)
    settings = get_settings()
    config = load_pipeline_config(pipeline)

    doc = extract_document(data, ext)
    if not doc.rows:
        raise PipelineError("No readable text was found in this report.", "no_text")

    parsed = parse_rows(doc.rows, config["tests"])
    if not parsed:
        other = "LFT" if pipeline == "blood_test" else "Blood Test"
        other_key = "lft" if pipeline == "blood_test" else "blood_test"
        hint = ""
        if parse_rows(doc.rows, load_pipeline_config(other_key)["tests"]):
            hint = f" It looks like it may contain {other} values — check that you selected the right category."
        raise PipelineError(f"No {config['title']} parameters were recognised in this report.{hint}",
                            "no_tests_found")

    results = validate_all(parsed, pipeline, sex, settings.ocr_min_confidence)
    warnings = list(doc.warnings)
    if any(r.flag.value == "MISSING" for r in results):
        warnings.append("Some expected tests are not in this report. They are listed as not checked, and no value "
                        "was assumed.")
    if any(r.flag.value in ("UNREADABLE", "UNSUPPORTED_UNIT") for r in results):
        warnings.append("Some values could not be read or use unsupported units; they were not flagged.")

    return LabSection(
        extraction_method=doc.method,
        pages=doc.pages,
        report_date=find_report_date(doc.full_text),
        results=results,
        summary=summarize(results),
        warnings=warnings,
    )
