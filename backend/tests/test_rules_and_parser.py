from app.schemas.models import Flag
from app.services.explanation.safety import contradicts_flag, contradicts_summary, find_violations
from app.services.lab.extraction import Row
from app.services.lab.parser import find_report_date, parse_date, parse_rest, parse_rows
from app.services.lab.rules import load_pipeline_config, validate_all
from app.services.lab.units import normalize_unit


def _row(text: str, conf: float = 1.0) -> Row:
    return Row(text=text, page=1, bbox=[0, 0, 10, 10], conf=conf)


def _validate(lines: list[str], pipeline: str, sex=None, conf=1.0):
    tests = load_pipeline_config(pipeline)["tests"]
    parsed = parse_rows([_row(t, conf) for t in lines], tests)
    return {r.key: r for r in validate_all(parsed, pipeline, sex, 0.35)}


def test_parse_rest_variants():
    assert parse_rest(" 11.2 g/dL 13.0 - 17.0") == ("11.2", 11.2, "g/dL", 13.0, 17.0)
    assert parse_rest(" 78 U/L < 56")[1:] == (78.0, "U/L", None, 56.0)
    assert parse_rest(" 7,800 cells/cumm 4000-11000")[1:] == (7800.0, "cells/cumm", 4000.0, 11000.0)
    raw, val, unit, lo, hi = parse_rest(" 7.8 x10^3/µL 4.0 - 11.0")
    assert (val, lo, hi) == (7.8, 4.0, 11.0) and normalize_unit(unit) == "10^3/ul"
    assert parse_rest(" : H 1.8 mg/dL (0.2-1.2)")[1:] == (1.8, "mg/dL", 0.2, 1.2)


def test_flags_are_deterministic():
    r = _validate(["ALT (SGPT) 78 U/L 7 - 56", "AST 30 U/L 10 - 40", "Albumin 3.0 g/dL 3.5 - 5.0"], "lft")
    assert r["alt"].flag == Flag.HIGH
    assert r["ast"].flag == Flag.WITHIN
    assert r["albumin"].flag == Flag.LOW


def test_boundaries_are_within():
    r = _validate(["AST 40 U/L 10 - 40", "ALT 7 U/L 7 - 56"], "lft")
    assert r["ast"].flag == Flag.WITHIN and r["alt"].flag == Flag.WITHIN


def test_unit_conversion_supported_only():
    r = _validate(["Total Bilirubin 34.2 µmol/L 3.4 - 20.5", "Albumin 40 g/L 35 - 50",
                   "ALT 50 furlongs 7 - 56"], "lft")
    assert abs(r["total_bilirubin"].value - 2.0) < 0.01 and r["total_bilirubin"].flag == Flag.HIGH
    assert r["albumin"].value == 4.0 and r["albumin"].unit == "g/dL"
    assert r["alt"].flag == Flag.UNSUPPORTED_UNIT and r["alt"].value is None


def test_missing_and_unreadable_are_flagged_not_guessed():
    r = _validate(["ALT (SGPT) 78 U/L 7 - 56", "AST (SGOT) -- U/L 10 - 40"], "lft")
    assert r["ggt"].flag == Flag.MISSING and r["ggt"].value is None
    assert r["ast"].flag == Flag.UNREADABLE and r["ast"].value is None
    low_conf = _validate(["ALT 78 U/L 7 - 56"], "lft", conf=0.2)
    assert low_conf["alt"].flag == Flag.UNREADABLE


def test_config_range_used_only_without_printed_range():
    r = _validate(["Haemoglobin 12.5 g/dL"], "blood_test", sex="male")
    assert r["haemoglobin"].reference_source == "config"
    assert r["haemoglobin"].flag == Flag.LOW  # male default 13.0-17.0
    r2 = _validate(["Haemoglobin 12.5 g/dL 12.0 - 15.0"], "blood_test", sex="male")
    assert r2["haemoglobin"].reference_source == "report" and r2["haemoglobin"].flag == Flag.WITHIN


def test_alias_longest_match():
    r = _validate(["MCH 27.3 pg 27 - 32", "MCHC 30.7 g/dL 31.5 - 34.5"], "blood_test")
    assert r["mch"].value == 27.3 and r["mchc"].value == 30.7
    r = _validate(["Albumin 4.0 g/dL 3.5 - 5.0", "A/G Ratio 1.3 1.1 - 2.5"], "lft")
    assert r["albumin"].value == 4.0 and r["ag_ratio"].value == 1.3


def test_implausible_value_not_flagged():
    r = _validate(["Haemoglobin 112 g/dL 13 - 17"], "blood_test")
    assert r["haemoglobin"].flag == Flag.UNREADABLE


def test_safety_filter():
    assert find_violations("You have liver disease.")
    assert find_violations("Take 500 mg of this twice daily.")
    assert find_violations("You should start taking supplements.")
    assert not find_violations("Your ALT of 78 U/L is above the range printed on your report.")
    assert not find_violations("Bilirubin 1.8 mg/dL is above range; please talk to a doctor.")
    assert contradicts_flag("This is below the normal range.", "HIGH")
    assert not contradicts_flag("This is above the reference range.", "HIGH")


def test_safety_filter_blocks_false_reassurance_and_diseases():
    assert contradicts_flag("Your ALT is within the normal range.", "HIGH")
    assert contradicts_flag("Your ALT of 78 is normal.", "HIGH")
    assert contradicts_flag("Your GGT is normal.", "MISSING")
    assert contradicts_summary("All of your results are within range.", {"HIGH", "WITHIN"})
    for text in ("This suggests hepatitis or cirrhosis.", "This is consistent with fatty liver disease.",
                 "You do not need a doctor for this.", "There is nothing to worry about.",
                 "Consider milk thistle to lower it.", "You may be suffering from jaundice.",
                 "The CT scan analysis indicates no abnormalities were detected."):
        assert find_violations(text), text


def test_safety_filter_allows_plain_statements():
    for text, flag in (("You have a high ALT.", "HIGH"), ("This is slightly higher than normal.", "HIGH"),
                       ("Your value of 30 is not above the range; it is normal.", "WITHIN"),
                       ("GGT was not found, so it could not be assessed.", "MISSING")):
        assert not find_violations(text) and not contradicts_flag(text, flag), text
    assert not contradicts_summary("Not all values are within range.", {"HIGH", "WITHIN"})


def test_values_marked_abnormal_are_still_assessed():
    # the unit is printed after the range, and a marker stands where the unit is expected
    r = _validate(["ALT (SGPT) 310 High 7 - 56 U/L", "Albumin 2.1 L** 3.5 - 5.0 g/dL",
                   "A/G Ratio 0.8 Low 1.1 - 2.5"], "lft")
    assert (r["alt"].value, r["alt"].flag) == (310, Flag.HIGH)
    assert r["albumin"].flag == Flag.LOW and r["ag_ratio"].flag == Flag.LOW
    r = _validate(["Platelet Count 150000 Borderline 150000 - 410000 cumm"], "blood_test")
    assert (r["platelets"].value, r["platelets"].flag) == (150, Flag.WITHIN)


def test_unit_spellings():
    for unit in ("thou/mm3", "10³/µL", "x10^3 / uL", "K/mcL", "10*3/cumm", "10e3/uL"):
        r = _validate([f"WBC Count 7.8 {unit} 4.0 - 11.0"], "blood_test")
        assert (r["wbc"].value, r["wbc"].flag) == (7.8, Flag.WITHIN), unit
    for unit in ("/cmm", "cells/cu.mm", "cumm", "/mm³"):
        assert _validate([f"WBC Count 7,800 {unit} 4000 - 11000"], "blood_test")["wbc"].value == 7.8, unit
    assert normalize_unit("U/I") == "u/l"


def test_footnotes_and_second_ranges_are_not_read_as_results():
    r = _validate(["Hemoglobin 02 14.9 g/dL 11.1-15.9", "Monocytes 05 2 - 10 %",
                   "Neutrophils 73 % 40 - 80 7716 /cmm 2000 - 6700"], "blood_test")
    assert r["haemoglobin"].value == 14.9
    assert r["monocytes"].value == 5
    assert (r["neutrophils"].value, r["neutrophils"].reference_high) == (73, 80)
    assert parse_rest(" <0.1 mg/dL 0.0 - 0.3")[1:] == (0.1, "mg/dL", 0.0, 0.3)


def test_ocr_range_that_lost_its_decimal_point_is_not_used():
    line = ["Direct Bilirubin 0.5 mg/dL 00 - 03"]
    assert _validate(line, "lft", conf=0.9)["direct_bilirubin"].flag == Flag.UNREADABLE
    assert _validate(["Direct Bilirubin 0.5 mg/dL 0.0 - 0.3"], "lft", conf=0.9)["direct_bilirubin"].flag == Flag.HIGH


def test_report_dates():
    assert find_report_date("DOB : 01/01/1970\nReported : 16/5/2023\nCollected : 14/5/2023 11:03") == "14/5/2023"
    assert find_report_date("Date of Birth: 01/01/1970") is None
    for printed, iso in (("21-Jan-25", "2025-01-21"), ("20-Feb-2023", "2023-02-20"), ("05/11/2026", "2026-11-05"),
                         ("01/21/2025", "2025-01-21"), ("2023-05-14", "2023-05-14")):
        assert parse_date(printed) == iso, printed
