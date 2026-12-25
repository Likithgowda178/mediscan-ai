"""Train + evaluate a per-modality CNN for imaging Pipelines 3-5 (PyTorch).

One script, three separate models (never shared weights):
  --modality ultrasound   normal vs fatty_liver           (Byra et al. B-mode dataset)
  --modality ct           no_lesion_detected vs lesion_suspected   EXPERIMENTAL (LiTS slices)
  --modality mri          liver_not_in_slice vs liver_in_slice     EXPERIMENTAL (CHAOS MR slices)

Input: a manifest CSV with columns  path,label,patient_id
  (made by prepare_datasets.py; `path` relative to the manifest's folder).
Images go through the SAME preprocessing functions the backend uses at inference.
Split is PATIENT-LEVEL (GroupShuffleSplit) so no patient appears in two splits.
The saved file also describes the training images in feature space, so the backend can
tell when an upload looks different from everything the model has seen.

Usage (from project root, after `pip install -r ml_pipelines/requirements.txt`):
  backend\\.venv\\Scripts\\python ml_pipelines\\imaging\\train_imaging_cnn.py --modality ultrasound ^
      --manifest ml_pipelines\\data\\ultrasound\\manifest.csv --epochs 25
Output: ml_pipelines/artifacts/<modality>_cnn.pt and <modality>_metrics.json,
        and backend/models/<modality>_cnn.onnx, which is what the app loads

Add --folds 5 for patient-level cross-validation. It trains five more models (about 20 minutes on a
CPU), saves only their scores, and is a fairer estimate than one split of a small dataset.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import (accuracy_score, confusion_matrix, f1_score, precision_score, recall_score,
                             roc_auc_score)
from sklearn.model_selection import GroupShuffleSplit, StratifiedGroupKFold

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
    sys.exit("PyTorch is required: pip install -r ml_pipelines/requirements.txt")

sys.path.insert(0, str(ROOT / "ml_pipelines"))
from cnn import LiverCNN  # noqa: E402
from export_for_app import export_cnn  # noqa: E402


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


def predict(model, loader, device) -> tuple[np.ndarray, np.ndarray]:
    """True labels and the probability of the second (finding) class."""
    model.eval()
    ys, ps = [], []
    with torch.inference_mode():
        for x, y in loader:
            ys.append(y.numpy())
            ps.append(torch.softmax(model(x.to(device)), dim=1)[:, 1].cpu().numpy())
    return np.concatenate(ys), np.concatenate(ps)


def scores(y: np.ndarray, p: np.ndarray) -> dict:
    pred = (p > 0.5).astype(int)
    return {
        "accuracy": round(accuracy_score(y, pred), 4),
        "precision": round(precision_score(y, pred, zero_division=0), 4),
        "recall": round(recall_score(y, pred, zero_division=0), 4),
        "f1": round(f1_score(y, pred, zero_division=0), 4),
        "roc_auc": round(float(roc_auc_score(y, p)), 4) if len(set(y)) > 1 else None,
        "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1]).tolist(),
        "n": len(y),
    }


def patient_accuracy(df: pd.DataFrame, y: np.ndarray, p: np.ndarray) -> dict:
    """One answer per patient (mean score of the patient's images), since those images look alike."""
    per = pd.DataFrame({"id": df["patient_id"].values, "y": y, "p": p}).groupby("id").mean()
    return {"correct": int(((per.p > 0.5) == (per.y > 0.5)).sum()), "patients": len(per)}


def split_off_patients(df: pd.DataFrame, share: float, seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    rest, part = next(GroupShuffleSplit(n_splits=1, test_size=share, random_state=seed)
                      .split(df, groups=df["patient_id"]))
    return df.iloc[rest], df.iloc[part]


def fit(train_df: pd.DataFrame, val_df: pd.DataFrame, loader, labels: list[str], device: str, args):
    """Train one CNN with early stopping on the validation loss."""
    torch.manual_seed(args.seed)
    np.random.seed(args.seed)
    model = LiverCNN(len(labels)).to(device)
    counts = np.bincount([labels.index(name) for name in train_df.label], minlength=len(labels)).astype(float)
    weights = torch.tensor(counts.sum() / (len(labels) * np.maximum(counts, 1)), dtype=torch.float32, device=device)
    ce = nn.CrossEntropyLoss(weight=weights)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, factor=0.5, patience=2)
    train, val = loader(train_df, True), loader(val_df, False)

    best_loss, best_state, bad = float("inf"), None, 0
    for epoch in range(1, args.epochs + 1):
        model.train()
        for x, y in train:
            opt.zero_grad()
            ce(model(x.to(device)), y.to(device)).backward()
            opt.step()
        y, p = predict(model, val, device)
        val_loss = float(-np.log(np.clip(np.where(y == 1, p, 1 - p), 1e-7, 1)).mean())
        sched.step(val_loss)
        print(f"epoch {epoch:3d}  val_loss={val_loss:.4f}  val_acc={((p > 0.5) == y).mean():.3f}")
        if val_loss < best_loss - 1e-4:
            best_loss, bad = val_loss, 0
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= args.patience:
                print("Early stopping.")
                break
    model.load_state_dict(best_state)
    return model.eval()


def describe_training_images(model, loader, device) -> dict:
    """Feature mean and std of the training images, and the largest distance among them."""
    with torch.inference_mode():
        f = torch.cat([model.embed(x.to(device)).cpu() for x, _ in loader])
    mean, std = f.mean(0), f.std(0) + 1e-6
    distance = ((f - mean) / std).square().mean(dim=1).sqrt()
    return {"mean": mean, "std": std, "max_distance": float(distance.max())}


def cross_validate(df: pd.DataFrame, loader, labels: list[str], device: str, args) -> dict:
    folds = StratifiedGroupKFold(n_splits=args.folds, shuffle=True, random_state=args.seed)
    p = np.zeros(len(df))
    y = np.array([labels.index(name) for name in df.label])
    accuracy = []
    for k, (rest, test) in enumerate(folds.split(df, y, groups=df["patient_id"]), start=1):
        print(f"\nFold {k} of {args.folds}")
        train_df, val_df = split_off_patients(df.iloc[rest], 0.18, args.seed)
        _, p[test] = predict(fit(train_df, val_df, loader, labels, device, args), loader(df.iloc[test], False), device)
        accuracy.append(round(float(((p[test] > 0.5) == y[test]).mean()), 4))
    return {"folds": args.folds, "fold_accuracy": accuracy, "all_images": scores(y, p),
            "all_patients": patient_accuracy(df, y, p),
            "majority_class_accuracy": round(float(max(y.mean(), 1 - y.mean())), 4)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modality", required=True, choices=[m.value for m in Modality])
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--epochs", type=int, default=25)
    ap.add_argument("--batch", type=int, default=16)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--patience", type=int, default=6)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--folds", type=int, default=0, help="also run patient-level cross-validation")
    ap.add_argument("--out", default=str(ROOT / "ml_pipelines" / "artifacts"))
    args = ap.parse_args()

    modality = Modality(args.modality)
    labels = list(SPECS[modality].labels)
    manifest = Path(args.manifest)
    df = pd.read_csv(manifest)
    unknown = set(df["label"]) - set(labels)
    if unknown:
        sys.exit(f"Unknown labels {unknown}; expected {labels}")

    rest, test_df = split_off_patients(df, 0.15, args.seed)
    train_df, val_df = split_off_patients(rest, 0.15 / 0.85, args.seed)
    patients = {name: int(d.patient_id.nunique())
                for name, d in (("train", train_df), ("validation", val_df), ("test", test_df))}
    print(f"Patients {patients}  |  images {len(train_df)}/{len(val_df)}/{len(test_df)}")

    def loader(d: pd.DataFrame, training: bool) -> DataLoader:
        return DataLoader(SliceDataset(d, manifest.parent, modality, labels, training), batch_size=args.batch,
                          shuffle=training)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = fit(train_df, val_df, loader, labels, device, args)
    (val_y, val_p), (test_y, test_p) = (predict(model, loader(d, False), device) for d in (val_df, test_df))
    metrics = {"validation": scores(val_y, val_p), "test": scores(test_y, test_p),
               "test_patients": patient_accuracy(test_df, test_y, test_p),
               "class_labels": labels, "patient_level_split": True, "patients": patients}
    if args.folds:
        metrics["cross_validation"] = cross_validate(df, loader, labels, device, args)

    metrics = json.loads(json.dumps(metrics))  # plain numbers only, so the file loads with weights_only=True

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    familiar = describe_training_images(model, loader(train_df, False), device)
    checkpoint = out / f"{modality.value}_cnn.pt"
    torch.save({"state_dict": model.cpu().state_dict(), "class_labels": labels, "modality": modality.value,
                "input_size": 224, "metrics": metrics, "manifest": str(manifest), "familiar": familiar,
                "trained_at": datetime.now(timezone.utc).isoformat()}, checkpoint)
    (out / f"{modality.value}_metrics.json").write_text(json.dumps(metrics, indent=2))
    print("\nHeld-out TEST (patient-level):", json.dumps(metrics["test"]), metrics["test_patients"])
    export_cnn(checkpoint)
    print("Restart the backend to load it.")


if __name__ == "__main__":
    main()
