"""Generate SYNTHETIC sample files so MediScan AI runs end-to-end without real data.

Outputs (in <project>/sample_data/):
  blood_test_report.pdf        digital CBC report (some LOW/HIGH, unit conversions)
  lft_report.pdf               digital LFT report (µmol/L + g/L conversions, GGT missing)
  lft_report_followup.pdf      later LFT report for the trend chart
  lft_report_scan.png          rasterised LFT report (needs an OCR engine)
  ultrasound_sample.png        synthetic B-mode-like sector image
  ct_series.zip                12-slice synthetic CT DICOM series with real HU values
  mri_series.zip               synthetic MR DICOM study with a T1DUAL and a T2SPIR series
  wrong_type_example.dcm       a DICOM file, to demo category/type mismatch rejection

All patient data is fictitious. Run from the project root:
  backend\\.venv\\Scripts\\python ml_pipelines\\fixtures\\generate_fixtures.py
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pymupdf

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "sample_data"
RNG = np.random.default_rng(42)


# ---------------------------------------------------------------- lab PDFs
def lab_pdf(path: Path, title: str, date: str, rows: list[tuple[str, str, str, str]]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    teal = (0.06, 0.30, 0.36)
    page.draw_rect(pymupdf.Rect(0, 0, 595, 70), color=teal, fill=teal)
    page.insert_text((36, 32), "MEDISCAN DEMO LABORATORY (SYNTHETIC SAMPLE)", fontsize=15, fontname="hebo", color=(1, 1, 1))
    page.insert_text((36, 52), "Synthetic report generated for MediScan AI testing - not a real patient",
                     fontsize=9, fontname="helv", color=(1, 1, 1))
    y = 98
    for label, value in [("Patient Name:", "Demo Patient"), ("Age / Sex:", "45 Y / Male"),
                         ("Report Date:", date), ("Sample:", "Serum / EDTA whole blood")]:
        page.insert_text((36, y), label, fontsize=10, fontname="hebo")
        page.insert_text((130, y), value, fontsize=10, fontname="helv")
        y += 16
    y += 12
    page.insert_text((36, y), title, fontsize=13, fontname="hebo", color=teal)
    y += 22
    cols = [36, 250, 330, 430]
    for x, h in zip(cols, ["Test", "Result", "Unit", "Reference Range"]):
        page.insert_text((x, y), h, fontsize=10, fontname="hebo")
    page.draw_line((36, y + 5), (560, y + 5), color=(0.6, 0.6, 0.6), width=0.6)
    y += 22
    for name, value, unit, ref in rows:
        for x, txt in zip(cols, [name, value, unit, ref]):
            page.insert_text((x, y), txt, fontsize=10, fontname="helv")
        y += 19
    y += 20
    page.insert_text((36, y), "*** End of report ***  Interpret results with clinical correlation.",
                     fontsize=8.5, fontname="helv", color=(0.4, 0.4, 0.4))
    data = doc.tobytes()
    path.write_bytes(data)
    return data


BLOOD_ROWS = [
    ("Haemoglobin", "11.2", "g/dL", "13.0 - 17.0"),
    ("Total WBC Count", "7,800", "cells/cumm", "4000 - 11000"),
    ("Platelet Count", "1.2", "lakhs/cumm", "1.5 - 4.1"),
    ("RBC Count", "4.1", "million/cumm", "4.5 - 5.5"),
    ("Packed Cell Volume (PCV)", "36.5", "%", "40 - 50"),
    ("MCV", "89.0", "fL", "83 - 101"),
    ("MCH", "27.3", "pg", "27 - 32"),
    ("MCHC", "30.7", "g/dL", "31.5 - 34.5"),
    ("RDW-CV", "15.2", "%", "11.6 - 14.0"),
    ("Neutrophils", "62", "%", "40 - 80"),
    ("Lymphocytes", "30", "%", "20 - 40"),
    ("Eosinophils", "3", "%", "1 - 6"),
    ("Monocytes", "5", "%", "2 - 10"),
    ("Basophils", "0", "%", "0 - 2"),
]

LFT_ROWS = [
    ("Total Bilirubin", "30.8", "µmol/L", "3.4 - 20.5"),
    ("Direct Bilirubin", "0.5", "mg/dL", "0.0 - 0.3"),
    ("Indirect Bilirubin", "1.3", "mg/dL", "0.2 - 0.9"),
    ("ALT (SGPT)", "78", "U/L", "< 56"),
    ("AST (SGOT)", "62", "U/L", "5 - 40"),
    ("Alkaline Phosphatase", "132", "IU/L", "44 - 147"),
    ("Total Protein", "7.1", "g/dL", "6.0 - 8.3"),
    ("Albumin", "38", "g/L", "35 - 50"),
    ("Globulin", "3.3", "g/dL", "2.0 - 3.5"),
    ("A/G Ratio", "1.15", "", "1.1 - 2.5"),
]

LFT_FOLLOWUP_ROWS = [
    ("Total Bilirubin", "1.3", "mg/dL", "0.2 - 1.2"),
    ("Direct Bilirubin", "0.3", "mg/dL", "0.0 - 0.3"),
    ("ALT (SGPT)", "58", "U/L", "< 56"),
    ("AST (SGOT)", "41", "U/L", "5 - 40"),
    ("Alkaline Phosphatase", "118", "IU/L", "44 - 147"),
    ("Gamma GT (GGT)", "45", "U/L", "9 - 48"),
    ("Total Protein", "7.3", "g/dL", "6.0 - 8.3"),
    ("Albumin", "4.1", "g/dL", "3.5 - 5.0"),
    ("A/G Ratio", "1.28", "", "1.1 - 2.5"),
]


def rasterize(pdf_bytes: bytes, path: Path) -> None:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    pix = doc[0].get_pixmap(matrix=pymupdf.Matrix(2, 2))
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, pix.n)
    img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    # mimic a phone scan: slight noise + blur
    noise = RNG.normal(0, 6, img.shape).astype(np.int16)
    img = np.clip(img.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    img = cv2.GaussianBlur(img, (3, 3), 0)
    cv2.imwrite(str(path), img)


# ---------------------------------------------------------------- ultrasound
def ultrasound(path: Path) -> None:
    h, w = 480, 640
    img = np.zeros((h, w), np.float32)
    yy, xx = np.mgrid[0:h, 0:w]
    apex = (w / 2, 30)
    ang = np.degrees(np.arctan2(xx - apex[0], yy - apex[1]))
    r = np.hypot(xx - apex[0], yy - apex[1])
    sector = (np.abs(ang) < 38) & (r > 20) & (r < 430)
    speckle = RNG.rayleigh(0.35, (h, w)).astype(np.float32)
    speckle = cv2.GaussianBlur(speckle, (3, 7), 0)
    depth_gain = np.clip(1.15 - r / 600, 0.3, 1.2)
    tissue = speckle * depth_gain
    vessel = ((xx - 300) ** 2 / 900 + (yy - 260) ** 2 / 300) < 1
    tissue[vessel] *= 0.15
    img[sector] = tissue[sector]
    img = np.clip(img / img.max() * 255 * 1.1, 0, 255).astype(np.uint8)
    cv2.putText(img, "SYNTHETIC  LIVER  B-MODE  DEMO", (20, 470), cv2.FONT_HERSHEY_SIMPLEX, 0.5, 200, 1)
    cv2.putText(img, "3.5MHz", (560, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, 200, 1)
    cv2.imwrite(str(path), img)


# ---------------------------------------------------------------- DICOM helpers
def _dicom_bytes(pixels_u16: np.ndarray, modality: str, series_uid: str, study_uid: str, inst: int,
                 z: float, extra: dict) -> bytes:
    import pydicom
    from pydicom.dataset import Dataset, FileMetaDataset
    from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, MRImageStorage, generate_uid

    sop_class = CTImageStorage if modality == "CT" else MRImageStorage
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = sop_class
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID = sop_class
    ds.SOPInstanceUID = meta.MediaStorageSOPInstanceUID
    ds.Modality = modality
    ds.PatientName = "SYNTHETIC^DEMO"
    ds.PatientID = "SYNTH-0001"
    ds.StudyInstanceUID = study_uid
    ds.SeriesInstanceUID = series_uid
    ds.InstanceNumber = inst
    ds.ImagePositionPatient = [0.0, 0.0, z]
    ds.PixelSpacing = [0.78, 0.78]
    ds.SliceThickness = 5.0
    ds.Rows, ds.Columns = pixels_u16.shape
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0
    for k, v in extra.items():
        setattr(ds, k, v)
    ds.PixelData = pixels_u16.astype(np.uint16).tobytes()

    buf = io.BytesIO()
    try:
        pydicom.dcmwrite(buf, ds, enforce_file_format=True)
    except TypeError:  # pydicom < 3
        ds.is_little_endian, ds.is_implicit_VR = True, False
        pydicom.dcmwrite(buf, ds, write_like_original=False)
    return buf.getvalue()


def _phantom(size: int, k: int, n: int, liver_value: float, body: float, fat: float, air: float,
             noise: float) -> np.ndarray:
    yy, xx = np.mgrid[0:size, 0:size]
    c = size / 2
    img = np.full((size, size), air, np.float32)
    body_mask = ((xx - c) / (size * 0.44)) ** 2 + ((yy - c) / (size * 0.34)) ** 2 < 1
    inner = ((xx - c) / (size * 0.40)) ** 2 + ((yy - c) / (size * 0.30)) ** 2 < 1
    img[body_mask] = fat
    img[inner] = body
    # liver on the image-left (patient's right); size varies across slices
    s = 0.6 + 0.4 * np.sin(np.pi * (k + 1) / (n + 1))
    liver = ((xx - size * 0.36) / (size * 0.17 * s)) ** 2 + ((yy - size * 0.45) / (size * 0.15 * s)) ** 2 < 1
    img[liver] = liver_value
    spine = (xx - c) ** 2 + (yy - size * 0.72) ** 2 < (size * 0.05) ** 2
    img[spine] = body * 8 if body > 100 else 700
    return img + RNG.normal(0, noise, img.shape).astype(np.float32)


def ct_series(path: Path, n: int = 12) -> None:
    from pydicom.uid import generate_uid

    study, series = generate_uid(), generate_uid()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for k in range(n):
            hu = _phantom(256, k, n, liver_value=58, body=40, fat=-100, air=-1000, noise=12)
            stored = np.clip(hu + 1024, 0, 4095)
            data = _dicom_bytes(stored, "CT", series, study, k + 1, k * 5.0,
                                {"RescaleIntercept": -1024, "RescaleSlope": 1,
                                 "SeriesDescription": "ABDOMEN PORTAL VENOUS (SYNTHETIC)"})
            z.writestr(f"CT_SERIES/slice_{k + 1:03d}.dcm", data)


def mri_series(path: Path, n: int = 10) -> None:
    from pydicom.uid import generate_uid

    study = generate_uid()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for desc, tr, te, liver, body, fat in [("T1DUAL InPhase", 150.0, 4.4, 420, 300, 900),
                                                ("T2SPIR", 1800.0, 85.0, 180, 260, 120)]:
            series = generate_uid()
            for k in range(n):
                img = _phantom(256, k, n, liver_value=liver, body=body, fat=fat, air=5, noise=15)
                data = _dicom_bytes(np.clip(img, 0, 4095), "MR", series, study, k + 1, k * 6.0,
                                    {"SeriesDescription": desc, "RepetitionTime": tr, "EchoTime": te})
                z.writestr(f"MRI_STUDY/{desc.split()[0]}/img_{k + 1:03d}.dcm", data)


def main() -> None:
    OUT.mkdir(exist_ok=True)
    lab_pdf(OUT / "blood_test_report.pdf", "COMPLETE BLOOD COUNT (CBC)", "05/11/2026", BLOOD_ROWS)
    lft = lab_pdf(OUT / "lft_report.pdf", "LIVER FUNCTION TEST (LFT)", "05/11/2026", LFT_ROWS)
    lab_pdf(OUT / "lft_report_followup.pdf", "LIVER FUNCTION TEST (LFT)", "10/12/2026", LFT_FOLLOWUP_ROWS)
    rasterize(lft, OUT / "lft_report_scan.png")
    ultrasound(OUT / "ultrasound_sample.png")
    ct_series(OUT / "ct_series.zip")
    mri_series(OUT / "mri_series.zip")
    with zipfile.ZipFile(OUT / "ct_series.zip") as z:
        (OUT / "wrong_type_example.dcm").write_bytes(z.read(z.namelist()[0]))
    for p in sorted(OUT.iterdir()):
        print(f"  {p.name:28s} {p.stat().st_size / 1024:8.1f} KB")
    print(f"Synthetic fixtures written to {OUT}")


if __name__ == "__main__":
    main()
