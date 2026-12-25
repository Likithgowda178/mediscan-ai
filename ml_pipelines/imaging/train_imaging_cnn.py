"""Train + evaluate a per-modality CNN for imaging Pipelines 3-5 (PyTorch).

One script, three separate models (never shared weights):
  --modality ultrasound   normal vs fatty_liver           (Byra et al. B-mode dataset)
  --modality ct           no_lesion_detected vs lesion_suspected   EXPERIMENTAL (LiTS slices)
  --modality mri          liver_not_in_slice vs liver_in_slice     EXPERIMENTAL (CHAOS MR slices)

Input: a manifest CSV with columns  path,label,patient_id
  (made by prepare_datasets.py; `path` relative to the manifest's folder).
Images go through the SAME preprocessing functions the backend uses at inference.
Split is PATIENT-LEVEL (GroupShuffleSplit) so no patient appears in two splits.

Usage (from project root, after `pip install -r backend/requirements-optional.txt`):
  backend\\.venv\\Scripts\\python ml_pipelines\\imaging\\train_imaging_cnn.py --modality ultrasound ^
      --manifest ml_pipelines\\data\\ultrasound\\manifest.csv --epochs 25
Output: ml_pipelines/artifacts/<modality>_cnn.pt and <modality>_metrics.json
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import GroupShuffleSplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.schemas.models import Modality  # noqa: E402
from app.services.imaging.models import SPECS  # noqa: E402
from app.services.imaging.preprocess import (preprocess_ct, preprocess_mri,  # noqa: E402
                                             preprocess_ultrasound)

try:
    import torch
    from torch import nn
    from torch.utils.data import DataLoader, Dataset
except ImportError:
    sys.exit("PyTorch is required: pip install -r backend/requirements-optional.txt")

from app.services.imaging.cnn import build_model  # noqa: E402


def load_image(path: Path, modality: Modality) -> np.ndarray:
    data = path.read_bytes()
    if modality == Modality.ULTRASOUND:
        return preprocess_ultrasound(data).slices[0]
    if modality == Modality.CT:
        return preprocess_ct([(path.name, data)]).slices[0]
    return preprocess_mri([(path.name, data)], None).slices[0]


class SliceDataset(Dataset):
    def __init__(self, df: pd.DataFrame, base: Path, modality: Modality, labels: list[str], augment: bool):
        self.items = [(base / p, labels.index(l)) for p, l in zip(df["path"], df["label"])]
        self.modality, self.augment = modality, augment
        self.cache: dict[int, np.ndarray] = {}

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        if i not in self.cache:
            self.cache[i] = load_image(self.items[i][0], self.modality)
        x = self.cache[i].copy()
        if self.augment:
            if self.modality != Modality.ULTRASOUND and np.random.rand() < 0.5:
                x = x[:, ::-1].copy()
            x = np.clip(x * np.random.uniform(0.9, 1.1) + np.random.uniform(-0.05, 0.05), 0, 1)
        return torch.from_numpy(x[None].astype(np.float32)), self.items[i][1]


def evaluate(model, loader, device) -> tuple[dict, float]:
    model.eval()
    ys, ps, loss_sum, n = [], [], 0.0, 0
    ce = nn.CrossEntropyLoss(reduction="sum")
    with torch.no_grad():
        for x, y in loader:
            x, y = x.to(device), y.to(device)
            out = model(x)
            loss_sum += ce(out, y).item()
            n += len(y)
            ys += y.tolist()
            ps += out.argmax(1).tolist()
    return {
        "accuracy": round(accuracy_score(ys, ps), 4),
        "precision": round(precision_score(ys, ps, zero_division=0), 4),
        "recall": round(recall_score(ys, ps, zero_division=0), 4),
        "f1": round(f1_score(ys, ps, zero_division=0), 4),
        "confusion_matrix": confusion_matrix(ys, ps, labels=[0, 1]).tolist(),
        "n": n,
    }, loss_sum / max(n, 1)


def patient_split(df: pd.DataFrame, seed: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    g1 = GroupShuffleSplit(n_splits=1, test_size=0.15, random_state=seed)
    tmp_idx, test_idx = next(g1.split(df, groups=df["patient_id"]))
    tmp = df.iloc[tmp_idx]
    g2 = GroupShuffleSplit(n_splits=1, test_size=0.15 / 0.85, random_state=seed)
    tr_idx, va_idx = next(g2.split(tmp, groups=tmp["patient_id"]))
    return tmp.iloc[tr_idx], tmp.iloc[va_idx], df.iloc[test_idx]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modality", required=True, choices=[m.value for m in Modality])
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--epochs", type=int, default=25)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--patience", type=int, default=6)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=str(ROOT / "ml_pipelines" / "artifacts"))
    args = ap.parse_args()

    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    modality = Modality(args.modality)
    labels = list(SPECS[modality].labels)
    manifest = Path(args.manifest)
    df = pd.read_csv(manifest)
    unknown = set(df["label"]) - set(labels)
    if unknown:
        sys.exit(f"Unknown labels {unknown}; expected {labels}")

    train_df, val_df, test_df = patient_split(df, args.seed)
    assert not (set(train_df.patient_id) & set(test_df.patient_id)), "patient leakage"
    print(f"Patients  train={train_df.patient_id.nunique()} val={val_df.patient_id.nunique()} "
          f"test={test_df.patient_id.nunique()}  |  images {len(train_df)}/{len(val_df)}/{len(test_df)}")

    base = manifest.parent
    mk = lambda d, aug, sh: DataLoader(SliceDataset(d, base, modality, labels, aug), batch_size=args.batch,
                                      shuffle=sh, num_workers=0)
    tr, va, te = mk(train_df, True, True), mk(val_df, False, False), mk(test_df, False, False)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = build_model(len(labels)).to(device)
    counts = np.bincount([labels.index(l) for l in train_df.label], minlength=len(labels)).astype(float)
    weights = torch.tensor(counts.sum() / (len(labels) * np.maximum(counts, 1)), dtype=torch.float32, device=device)
    ce = nn.CrossEntropyLoss(weight=weights)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.5, patience=2)

    best_loss, best_state, bad = float("inf"), None, 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        for x, y in tr:
            x, y = x.to(device), y.to(device)
            opt.zero_grad()
            loss = ce(model(x), y)
            loss.backward()
            opt.step()
        val_m, val_loss = evaluate(model, va, device)
        sched.step(val_loss)
        print(f"epoch {epoch:3d}  val_loss={val_loss:.4f}  val_acc={val_m['accuracy']:.3f}  val_f1={val_m['f1']:.3f}")
        if val_loss < best_loss - 1e-4:
            best_loss, bad = val_loss, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= args.patience:
                print("Early stopping.")
                break

    model.load_state_dict(best_state)
    test_m, _ = evaluate(model, te, device)
    val_m, _ = evaluate(model, va, device)
    metrics = {"validation": val_m, "test": test_m, "class_labels": labels,
               "patient_level_split": True,
               "patients": {"train": int(train_df.patient_id.nunique()), "validation": int(val_df.patient_id.nunique()),
                            "test": int(test_df.patient_id.nunique())}}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    torch.save({"state_dict": model.cpu().state_dict(), "class_labels": labels, "modality": modality.value,
                "input_size": 224, "metrics": metrics, "manifest": str(manifest),
                "trained_at": datetime.now(timezone.utc).isoformat()}, out / f"{modality.value}_cnn.pt")
    (out / f"{modality.value}_metrics.json").write_text(json.dumps(metrics, indent=2))
    print("\nHeld-out TEST (patient-level):", json.dumps(test_m))
    print(f"Saved -> {out / f'{modality.value}_cnn.pt'}  (restart the backend to load it)")


if __name__ == "__main__":
    main()
