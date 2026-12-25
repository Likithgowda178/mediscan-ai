"""Create a SYNTHETIC dataset with the ILPD (Indian Liver Patient Dataset) schema.

Only for running the pipeline without the real data. Values are random draws
loosely shaped like ILPD; they carry no medical information. For real results
download ILPD from the UCI Machine Learning Repository (dataset id 225) and pass
it to train_rf.py with --data.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
COLUMNS = ["Age", "Gender", "Total_Bilirubin", "Direct_Bilirubin", "Alkaline_Phosphotase",
           "Alamine_Aminotransferase", "Aspartate_Aminotransferase", "Total_Protiens", "Albumin",
           "Albumin_and_Globulin_Ratio", "Dataset"]


def make(n: int = 583, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    is_patient = rng.random(n) < 0.71          # ILPD is ~71% class 1
    age = np.clip(rng.normal(45, 16, n), 4, 90).round()
    gender = np.where(rng.random(n) < 0.76, "Male", "Female")

    def lognorm(mu_pos, mu_neg, sigma):
        mu = np.where(is_patient, mu_pos, mu_neg)
        return np.exp(rng.normal(np.log(mu), sigma, n))

    tb = lognorm(2.2, 0.9, 0.75).round(1)
    db = (tb * np.clip(rng.normal(0.38, 0.12, n), 0.1, 0.8)).round(1)
    alp = lognorm(320, 210, 0.45).round()
    alt = lognorm(70, 32, 0.8).round()
    ast = lognorm(95, 38, 0.85).round()
    tp = np.clip(rng.normal(np.where(is_patient, 6.4, 6.6), 1.0, n), 2.7, 9.6).round(1)
    alb = np.clip(rng.normal(np.where(is_patient, 3.05, 3.35), 0.75, n), 0.9, 5.5).round(1)
    glob = np.clip(tp - alb, 0.5, None)
    ag = (alb / glob).round(2)
    ag[rng.choice(n, 4, replace=False)] = np.nan   # ILPD has a few missing A/G values

    # label noise so the task is not trivially separable (ILPD accuracy is ~70%)
    label = np.where(is_patient, 1, 2)
    flip = rng.random(n) < 0.18
    label[flip] = 3 - label[flip]
    return pd.DataFrame(dict(zip(COLUMNS, [age, gender, tb, db, alp, alt, ast, tp, alb, ag, label])))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE.parent / "data" / "synthetic_ilpd.csv"))
    ap.add_argument("--n", type=int, default=583)
    args = ap.parse_args()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    make(args.n).to_csv(out, index=False)
    print(f"Wrote SYNTHETIC ILPD-structured data: {out}")
