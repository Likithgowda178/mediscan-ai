"""Train + evaluate the Random Forest on structured liver markers (ILPD schema).

Steps: load -> clean -> stratified train/val/test split (70/15/15) -> median
imputation (inside the pipeline, fitted on train only) -> feature selection by
importance on the training split -> small hyper-parameter search on validation
-> refit on train+val -> held-out test metrics (accuracy, precision, recall, F1,
ROC-AUC, confusion matrix) + feature importance -> repeated 5-fold cross-validation,
because one test split of 86 records says little about how good the model really is.

Target = the dataset's own label (ILPD 'Dataset': 1 = liver patient, 2 = not).
It never uses MediScan's LOW/WITHIN/HIGH flags.

Usage (from project root, after `pip install -r ml_pipelines/requirements.txt`):
  backend\\.venv\\Scripts\\python ml_pipelines\\random_forest\\train_rf.py
It uses ml_pipelines/data/ilpd.csv (or the file given with --data). If that is missing, it falls back to
synthetic demo data, and the app labels the model as synthetic.
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score, recall_score,
                             roc_auc_score)
from sklearn.model_selection import RepeatedStratifiedKFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline

HERE = Path(__file__).resolve().parent
ROOT_ML = HERE.parent
sys.path.insert(0, str(ROOT_ML))
from export_for_app import export_forest  # noqa: E402

RAW_COLUMNS = ["Age", "Gender", "Total_Bilirubin", "Direct_Bilirubin", "Alkaline_Phosphotase",
               "Alamine_Aminotransferase", "Aspartate_Aminotransferase", "Total_Protiens", "Albumin",
               "Albumin_and_Globulin_Ratio", "Dataset"]
RENAME = {"Age": "age", "Total_Bilirubin": "total_bilirubin", "Direct_Bilirubin": "direct_bilirubin",
          "Alkaline_Phosphotase": "alp", "Alamine_Aminotransferase": "alt",
          "Aspartate_Aminotransferase": "ast", "Total_Protiens": "total_protein", "Albumin": "albumin",
          "Albumin_and_Globulin_Ratio": "ag_ratio"}
FEATURES = ["age", "sex_male", "total_bilirubin", "direct_bilirubin", "alp", "alt", "ast",
            "total_protein", "albumin", "ag_ratio"]
SEED = 42


def load_ilpd(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    if "Age" not in df.columns:  # original UCI file has no header row
        df = pd.read_csv(path, header=None, names=RAW_COLUMNS)
    df.columns = [c.strip() for c in df.columns]
    if "Selector" in df.columns:
        df = df.rename(columns={"Selector": "Dataset"})
    return df


def clean(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series, dict]:
    report = {"rows_raw": int(len(df))}
    df = df.drop_duplicates()
    report["duplicates_removed"] = report["rows_raw"] - int(len(df))
    df = df.rename(columns=RENAME)
    df["sex_male"] = df["Gender"].astype(str).str.strip().str.lower().map({"male": 1.0, "female": 0.0})
    y = df["Dataset"].map({1: 1, 2: 0})
    keep = y.notna() & df["sex_male"].notna()
    df, y = df[keep], y[keep].astype(int)
    X = df[FEATURES].apply(pd.to_numeric, errors="coerce")
    X[X < 0] = np.nan  # physically impossible values -> missing (imputed later)
    report.update(rows_clean=int(len(X)), missing_per_feature={k: int(v) for k, v in X.isna().sum().items() if v},
                  class_balance={"liver_patient(1)": int(y.sum()), "non_patient(0)": int((1 - y).sum())})
    return X, y, report


def make_pipe(**rf_params) -> Pipeline:
    return Pipeline([
        ("impute", SimpleImputer(strategy="median")),
        ("rf", RandomForestClassifier(random_state=SEED, n_jobs=-1, class_weight="balanced", **rf_params)),
    ])


def metrics(y_true, y_pred, y_prob) -> dict:
    return {
        "accuracy": round(accuracy_score(y_true, y_pred), 4),
        "precision": round(precision_score(y_true, y_pred, zero_division=0), 4),
        "recall": round(recall_score(y_true, y_pred, zero_division=0), 4),
        "f1": round(f1_score(y_true, y_pred, zero_division=0), 4),
        "roc_auc": round(roc_auc_score(y_true, y_prob), 4) if len(set(y_true)) > 1 else None,
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=[0, 1]).tolist(),
        "confusion_matrix_labels": ["non_patient(0)", "liver_patient(1)"],
        "n": int(len(y_true)),
    }


def cross_validation(X, y, params: dict, folds: int = 5, repeats: int = 5) -> dict:
    scores = cross_validate(make_pipe(**params), X, y, scoring=["accuracy", "f1", "roc_auc"],
                            cv=RepeatedStratifiedKFold(n_splits=folds, n_repeats=repeats, random_state=SEED))
    return {"folds": folds, "repeats": repeats, "majority_class_accuracy": round(float(max(y.mean(), 1 - y.mean())), 4),
            **{m: {"mean": round(float(scores[f"test_{m}"].mean()), 4), "std": round(float(scores[f"test_{m}"].std()), 4)}
               for m in ("accuracy", "f1", "roc_auc")}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", help="ILPD CSV (default: ml_pipelines/data/ilpd.csv if it exists, else synthetic data)")
    ap.add_argument("--out", default=str(ROOT_ML / "artifacts"))
    args = ap.parse_args()

    data_path = Path(args.data) if args.data else ROOT_ML / "data" / "ilpd.csv"
    if args.data or data_path.exists():
        trained_on = f"ILPD file: {data_path.name}"
    else:
        from make_synthetic_ilpd import make

        data_path = ROOT_ML / "data" / "synthetic_ilpd.csv"
        data_path.parent.mkdir(parents=True, exist_ok=True)
        make().to_csv(data_path, index=False)
        trained_on = "SYNTHETIC ILPD-structured demo data (not real patients)"
        print("No ILPD file found: using SYNTHETIC demo data. Metrics below are NOT meaningful.\n")

    X, y, clean_report = clean(load_ilpd(data_path))

    # 70 / 15 / 15 stratified split
    X_tmp, X_test, y_tmp, y_test = train_test_split(X, y, test_size=0.15, stratify=y, random_state=SEED)
    X_train, X_val, y_train, y_val = train_test_split(X_tmp, y_tmp, test_size=0.15 / 0.85, stratify=y_tmp,
                                                      random_state=SEED)

    # Feature selection: importance from a preliminary forest fitted on TRAIN only.
    prelim = make_pipe(n_estimators=300).fit(X_train, y_train)
    imp = pd.Series(prelim.named_steps["rf"].feature_importances_, index=FEATURES).sort_values(ascending=False)
    selected = [f for f in imp.index if imp[f] >= 0.03]
    if len(selected) < 6:
        selected = list(imp.index[:6])
    print("Feature importance (preliminary):\n" + imp.round(4).to_string())
    print(f"Selected features: {selected}\n")

    # Hyper-parameter search on the validation split (F1).
    grid = {"n_estimators": [200, 400], "max_depth": [None, 6, 10], "min_samples_leaf": [1, 3, 5]}
    best, best_f1 = None, -1.0
    for n_est, depth, leaf in itertools.product(*grid.values()):
        params = dict(n_estimators=n_est, max_depth=depth, min_samples_leaf=leaf)
        p = make_pipe(**params).fit(X_train[selected], y_train)
        f1 = f1_score(y_val, p.predict(X_val[selected]))
        if f1 > best_f1:
            best, best_f1 = params, f1
    print(f"Best params on validation: {best} (F1={best_f1:.4f})")
    val_pipe = make_pipe(**best).fit(X_train[selected], y_train)
    val_metrics = metrics(y_val, val_pipe.predict(X_val[selected]), val_pipe.predict_proba(X_val[selected])[:, 1])

    # Final model: refit on train+val, evaluate once on the held-out test split.
    X_fit, y_fit = pd.concat([X_train, X_val]), pd.concat([y_train, y_val])
    final = make_pipe(**best).fit(X_fit[selected], y_fit)
    test_metrics = metrics(y_test, final.predict(X_test[selected]), final.predict_proba(X_test[selected])[:, 1])
    fi = sorted(({"feature": f, "importance": round(float(v), 4)}
                 for f, v in zip(selected, final.named_steps["rf"].feature_importances_)),
                key=lambda d: -d["importance"])

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    all_metrics = {"validation": val_metrics, "test": test_metrics,
                   "cross_validation": cross_validation(X[selected], y, best), "best_params": best,
                   "split": {"train": len(X_train), "validation": len(X_val), "test": len(X_test)},
                   "cleaning": clean_report}
    model = {"pipeline": final, "selected_features": selected, "feature_importance": fi,
             "metrics": all_metrics, "trained_on": trained_on,
             "trained_at": datetime.now(timezone.utc).isoformat(),
             "target": "ILPD Dataset label (1 = liver patient class, 0 = non-patient class)"}
    joblib.dump(model, out / "rf_model.joblib")
    (out / "rf_metrics.json").write_text(json.dumps({"trained_on": trained_on, **all_metrics,
                                                     "feature_importance": fi}, indent=2))
    print("\nHeld-out TEST metrics:")
    for k in ("accuracy", "precision", "recall", "f1", "roc_auc"):
        print(f"  {k:10s} {test_metrics[k]}")
    print(f"  confusion  {test_metrics['confusion_matrix']}  (rows=true, cols=pred; [non, patient])")
    print(f"  5x5 cross-validation: {json.dumps(all_metrics['cross_validation'])}")
    print()
    export_forest(model)


if __name__ == "__main__":
    main()
