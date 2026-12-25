"""Convert public datasets into PNG slices + manifest.csv for train_imaging_cnn.py.

Download the datasets yourself (respect each dataset's licence/terms):
  byra   Byra et al. 2018, "Transfer learning with deep CNNs for liver steatosis
         assessment in ultrasound images" — file dataset_liver_bmodes_steatosis_assessment_IJCARS.mat
  lits   LiTS challenge training volumes: volume-N.nii + segmentation-N.nii  (pip install nibabel)
  chaos  CHAOS challenge MR training set: CHAOS_Train_Sets/Train_Sets/MR/<id>/...

Examples (from project root):
  python ml_pipelines\\imaging\\prepare_datasets.py byra  --src path\\to\\file.mat   --out ml_pipelines\\data\\ultrasound
  python ml_pipelines\\imaging\\prepare_datasets.py lits  --src path\\to\\lits_dir   --out ml_pipelines\\data\\ct
  python ml_pipelines\\imaging\\prepare_datasets.py chaos --src path\\to\\Train_Sets\\MR --out ml_pipelines\\data\\mri
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.imaging.preprocess import ct_window, mri_normalize  # noqa: E402


def _writer(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    (out / "images").mkdir(exist_ok=True)
    f = open(out / "manifest.csv", "w", newline="")
    w = csv.writer(f)
    w.writerow(["path", "label", "patient_id"])
    return f, w


def _save(out: Path, name: str, img01: np.ndarray) -> str:
    rel = f"images/{name}.png"
    cv2.imwrite(str(out / rel), (np.clip(img01, 0, 1) * 255).astype(np.uint8))
    return rel


def byra(src: Path, out: Path) -> None:
    from scipy.io import loadmat

    data = loadmat(str(src))["data"][0]
    f, w = _writer(out)
    for entry in data:
        pid = str(np.squeeze(entry["id"]))
        cls = int(np.squeeze(entry["class"]))  # 0 = normal, 1 = fatty (>5% steatosis)
        images = np.asarray(entry["images"])
        for k in range(images.shape[0]):
            img = images[k].astype(np.float32)
            rel = _save(out, f"p{pid}_{k}", (img - img.min()) / (np.ptp(img) + 1e-6))
            w.writerow([rel, "fatty_liver" if cls == 1 else "normal", pid])
    f.close()


def lits(src: Path, out: Path, min_lesion_px: int = 50) -> None:
    import nibabel as nib

    f, w = _writer(out)
    for vol_path in sorted(src.glob("volume-*.nii*")):
        pid = vol_path.name.split("-")[1].split(".")[0]
        seg_path = next(src.glob(f"segmentation-{pid}.nii*"), None)
        if seg_path is None:
            continue
        vol = np.asarray(nib.load(str(vol_path)).dataobj, dtype=np.float32)
        seg = np.asarray(nib.load(str(seg_path)).dataobj)
        for z in range(vol.shape[2]):
            if (seg[:, :, z] >= 1).sum() < 500:  # keep slices that contain liver
                continue
            lesion = (seg[:, :, z] == 2).sum() >= min_lesion_px
            img = np.rot90(ct_window(vol[:, :, z]))
            rel = _save(out, f"lits{pid}_z{z:03d}", img)
            w.writerow([rel, "lesion_suspected" if lesion else "no_lesion_detected", f"lits{pid}"])
    f.close()


def chaos(src: Path, out: Path, min_liver_px: int = 100) -> None:
    import pydicom

    f, w = _writer(out)
    for case in sorted(p for p in src.iterdir() if p.is_dir()):
        for seq, dicom_dir in [("T2SPIR", case / "T2SPIR" / "DICOM_anon"),
                               ("T1DUAL", case / "T1DUAL" / "DICOM_anon" / "InPhase")]:
            ground = case / seq / "Ground"
            dcms, masks = sorted(dicom_dir.glob("*.dcm")), sorted(ground.glob("*.png"))
            if not dcms or len(dcms) != len(masks):
                continue
            for k, (d, m) in enumerate(zip(dcms, masks)):
                img = pydicom.dcmread(str(d)).pixel_array.astype(np.float32)
                mask = cv2.imread(str(m), cv2.IMREAD_GRAYSCALE)
                liver = ((mask >= 55) & (mask <= 70)).sum() >= min_liver_px
                rel = _save(out, f"chaos{case.name}_{seq}_{k:03d}", mri_normalize(img))
                w.writerow([rel, "liver_in_slice" if liver else "liver_not_in_slice", f"chaos{case.name}"])
    f.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("dataset", choices=["byra", "lits", "chaos"])
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    {"byra": byra, "lits": lits, "chaos": chaos}[a.dataset](Path(a.src), Path(a.out))
    print(f"Wrote {Path(a.out) / 'manifest.csv'}")
