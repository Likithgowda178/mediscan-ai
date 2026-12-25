"""Per-modality model interfaces for imaging Pipelines 3 (Ultrasound), 4 (CT) and 5 (MRI).

Each modality has its OWN model (never shared weights):
  * ultrasound -> ultrasound_cnn.pt   normal vs fatty liver (Byra et al. B-mode context)
  * ct         -> ct_cnn.pt           EXPERIMENTAL slice-level lesion presence (LiTS context)
  * mri        -> mri_cnn.pt          EXPERIMENTAL slice-level liver presence (CHAOS MR context)

If trained weights (and PyTorch) are missing, a clearly labelled *demo baseline*
heuristic runs instead so the end-to-end flow can be demonstrated. Its output is
NOT a trained model prediction and is flagged as such everywhere it is shown.

A trained model also stores what its training images look like in feature space, so an
image that is unlike them is marked inconclusive, and one that is very unlike them (a CT
slice uploaded as an ultrasound, for example) is rejected.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.schemas.models import Modality
from app.services.imaging.cnn import TORCH_AVAILABLE, build_model
from app.services.imaging.preprocess import PreprocessedInput

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ModalitySpec:
    labels: tuple[str, ...]
    weights_file: str
    display_name: str
    dataset_context: str
    aggregation: str  # how per-slice probabilities are combined


SPECS: dict[Modality, ModalitySpec] = {
    Modality.ULTRASOUND: ModalitySpec(
        ("normal", "fatty_liver"), "ultrasound_cnn.pt", "Ultrasound CNN (normal vs fatty liver)",
        "Byra et al. 2018 B-mode liver ultrasound (NAFLD) dataset structure", "single"),
    Modality.CT: ModalitySpec(
        ("no_lesion_detected", "lesion_suspected"), "ct_cnn.pt", "CT slice CNN (lesion presence) — experimental",
        "LiTS (Liver Tumor Segmentation) challenge, slice-level labels derived from masks", "max"),
    Modality.MRI: ModalitySpec(
        ("liver_not_in_slice", "liver_in_slice"), "mri_cnn.pt", "MRI slice CNN (liver presence) — experimental",
        "CHAOS MR (T1-DUAL / T2-SPIR), slice-level labels derived from liver masks", "mean"),
}


REJECT_FACTOR = 1.4   # times the largest distance seen among the training images


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


# ------------------------------------------------------------------ trained model
class TrainedModel:
    status = "trained"

    def __init__(self, path: Path, spec: ModalitySpec):
        import torch

        ckpt = torch.load(path, map_location="cpu", weights_only=True)
        self.labels = tuple(ckpt["class_labels"])
        self.model = build_model(len(self.labels))
        self.model.load_state_dict(ckpt["state_dict"])
        self.model.eval().to(memory_format=torch.channels_last)   # same result, faster on a CPU
        self.familiar = ckpt.get("familiar")   # feature mean, std and largest training distance
        self.name = f"{spec.display_name} [{path.name}]"

    @staticmethod
    def _tensor(slices: list[np.ndarray]):
        import torch

        x = torch.from_numpy(np.stack(slices)[:, None].astype(np.float32))
        return x.to(memory_format=torch.channels_last)

    def predict_slices(self, pre: PreprocessedInput) -> np.ndarray:
        import torch

        with torch.inference_mode():
            return torch.softmax(self.model(self._tensor(pre.slices)), dim=1).numpy()

    def unfamiliarity(self, pre: PreprocessedInput) -> float:
        """Distance from the training images; above 1 the input is further away than all of them."""
        import torch

        if not self.familiar:
            return 0.0
        with torch.inference_mode():
            z = (self.model.embed(self._tensor(pre.slices)) - self.familiar["mean"]) / self.familiar["std"]
        return float(z.square().mean(dim=1).sqrt().mean()) / self.familiar["max_distance"]


# ------------------------------------------------------------------ demo baselines
class DemoBaseline:
    """Untrained, hand-written image statistics. For pipeline demonstration ONLY."""

    status = "demo_baseline"

    def __init__(self, modality: Modality, spec: ModalitySpec):
        self.modality = modality
        self.labels = spec.labels
        self.name = f"Demo baseline heuristic ({modality.value}) — not a trained model"

    def unfamiliarity(self, _pre: PreprocessedInput) -> float:
        return 0.0   # nothing was trained, so there is nothing to compare with

    def predict_slices(self, pre: PreprocessedInput) -> np.ndarray:
        out = []
        for i, img in enumerate(pre.slices):
            h, w = img.shape
            if self.modality == Modality.ULTRASOUND:
                # Hyperechogenicity + posterior attenuation are the textbook B-mode cues.
                centre = img[:, w // 4: 3 * w // 4]
                near, far = centre[: h // 3].mean(), centre[2 * h // 3:].mean()
                brightness = float(centre.mean())
                attenuation = float((near - far) / (near + 1e-6))
                p = _sigmoid(6 * (brightness - 0.35) + 4 * (attenuation - 0.25))
            elif self.modality == Modality.CT:
                if pre.hu_slices is not None:
                    hu = pre.hu_slices[i]
                    hh, ww = hu.shape
                    roi = hu[hh // 4: 3 * hh // 4, ww // 4: 3 * ww // 4]
                    tissue = roi[(roi > -50) & (roi < 200)]
                    hypo = float(((tissue > 0) & (tissue < 35)).mean()) if tissue.size else 0.0
                    p = _sigmoid(10 * (hypo - 0.25))
                else:
                    roi = img[h // 4: 3 * h // 4, w // 4: 3 * w // 4]
                    p = _sigmoid(8 * (float(roi.std()) - 0.2))
            else:  # MRI: tissue occupancy of the image's left half (patient's right side)
                left = img[h // 6: 2 * h // 3, : w // 2]
                occupancy = float((left > 0.35).mean())
                p = _sigmoid(10 * (occupancy - 0.3))
            out.append([1 - p, p])
        return np.asarray(out, dtype=np.float32)


@lru_cache
def get_model(modality: Modality):
    spec = SPECS[modality]
    path = get_settings().model_path / spec.weights_file
    if TORCH_AVAILABLE and path.exists():
        try:
            return TrainedModel(path, spec)
        except Exception as exc:  # corrupted/incompatible checkpoint
            log.warning("Could not load %s (%s); using demo baseline", path, exc)
    return DemoBaseline(modality, spec)


def model_status() -> dict[str, str]:
    return {m.value: get_model(m).status for m in Modality}


def aggregate(probs: np.ndarray, how: str) -> np.ndarray:
    if len(probs) == 1 or how == "single":
        return probs[0]
    if how == "max":  # positive class = max over slices
        p = float(probs[:, 1].max())
        return np.asarray([1 - p, p])
    return probs.mean(axis=0)
