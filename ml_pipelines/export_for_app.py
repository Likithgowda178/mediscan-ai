"""Turn the trained models into the small files the app loads (backend/models/).

  artifacts/rf_model.joblib     -> backend/models/rf_model.npz + rf_model.json
  artifacts/<modality>_cnn.pt   -> backend/models/<modality>_cnn.onnx

The app then runs without scikit-learn and PyTorch, which are too large for Vercel. The answers are the
same. Both training scripts call this at the end, so you only need to run it yourself after copying a
trained model into ml_pipelines/artifacts/:   python ml_pipelines/export_for_app.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT_ML = Path(__file__).resolve().parent
ARTIFACTS = ROOT_ML / "artifacts"
APP_MODELS = ROOT_ML.parent / "backend" / "models"


def export_forest(saved: dict) -> None:
    """Every tree as plain number arrays. A tree's node numbers continue where the previous tree ended."""
    forest = saved["pipeline"].named_steps["rf"]
    trees = [t.tree_ for t in forest.estimators_]
    starts = np.cumsum([0] + [t.node_count for t in trees])
    left = [np.where(t.children_left < 0, -1, t.children_left + s) for t, s in zip(trees, starts)]
    right = [np.where(t.children_right < 0, -1, t.children_right + s) for t, s in zip(trees, starts)]
    votes = np.concatenate([t.value[:, 0, :] for t in trees])
    APP_MODELS.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        APP_MODELS / "rf_model.npz",
        roots=starts[:-1].astype(np.int32),
        left=np.concatenate(left).astype(np.int32),
        right=np.concatenate(right).astype(np.int32),
        feature=np.concatenate([t.feature for t in trees]).astype(np.int16),
        threshold=np.concatenate([t.threshold for t in trees]),
        probability=votes[:, 1] / votes.sum(axis=1),
        medians=saved["pipeline"].named_steps["impute"].statistics_,
    )
    about = {k: v for k, v in saved.items() if k != "pipeline"}
    (APP_MODELS / "rf_model.json").write_text(json.dumps(about, indent=1), encoding="utf-8")
    print(f"Saved -> {APP_MODELS / 'rf_model.npz'}")


def export_cnn(checkpoint: Path) -> None:
    import onnx
    import torch

    sys.path.insert(0, str(ROOT_ML / "imaging"))
    from cnn import LiverCNN

    class ForApp(torch.nn.Module):
        """One pass gives both answers the app needs: class probabilities and image features."""

        def __init__(self, cnn: LiverCNN):
            super().__init__()
            self.cnn = cnn

        def forward(self, images):
            features = self.cnn.embed(images)
            return torch.softmax(self.cnn.head[2:](features), dim=1), features

    saved = torch.load(checkpoint, map_location="cpu", weights_only=True)
    cnn = LiverCNN(len(saved["class_labels"]))
    cnn.load_state_dict(saved["state_dict"])
    APP_MODELS.mkdir(parents=True, exist_ok=True)
    target = APP_MODELS / f"{checkpoint.stem}.onnx"
    torch.onnx.export(ForApp(cnn.eval()).eval(), (torch.zeros(2, 1, 224, 224),), target, dynamo=True,
                      external_data=False, input_names=["images"], output_names=["probabilities", "features"],
                      dynamic_shapes={"images": {0: torch.export.Dim("n")}}, verbose=False)
    model = onnx.load(target)
    familiar = saved.get("familiar")
    onnx.helper.set_model_props(model, {
        "class_labels": json.dumps(saved["class_labels"]),
        "familiar": json.dumps(familiar and {"mean": familiar["mean"].tolist(), "std": familiar["std"].tolist(),
                                             "max_distance": familiar["max_distance"]}),
    })
    onnx.save(model, target)
    print(f"Saved -> {target}")


def main() -> None:
    if (ARTIFACTS / "rf_model.joblib").exists():
        import joblib

        export_forest(joblib.load(ARTIFACTS / "rf_model.joblib"))
    for checkpoint in sorted(ARTIFACTS.glob("*_cnn.pt")):
        export_cnn(checkpoint)


if __name__ == "__main__":
    main()
