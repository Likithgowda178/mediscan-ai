"""Imaging pipelines 3, 4 and 5: Ultrasound, CT Scan and MRI Scan.

Each modality is its own pipeline: its own input checks, preprocessing and model
(never shared weights). Output: predicted class + confidence, low-confidence and
experimental warnings, and a visual highlight map. Never mixed with lab flags.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from app.core.config import get_settings
from app.schemas.models import ImagingHighlight, ImagingResult, Modality
from app.services.errors import PipelineError
from app.services.imaging.highlight import occlusion_map, render_overlay
from app.services.imaging.models import REJECT_FACTOR, SPECS, aggregate, get_model
from app.services.imaging.preprocess import (PreprocessedInput, preprocess_ct, preprocess_mri,
                                             preprocess_ultrasound)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImagingPipeline:
    number: int
    label: str
    preprocess: Callable[[list[tuple[str, bytes]], str | None], PreprocessedInput]

    @property
    def name(self) -> str:
        return f"Pipeline {self.number} · {self.label}"


PIPELINES: dict[Modality, ImagingPipeline] = {
    Modality.ULTRASOUND: ImagingPipeline(3, "Ultrasound", lambda files, _seq: preprocess_ultrasound(files[0][1])),
    Modality.CT: ImagingPipeline(4, "CT Scan", lambda files, _seq: preprocess_ct(files)),
    Modality.MRI: ImagingPipeline(5, "MRI Scan", lambda files, seq: preprocess_mri(files, seq)),
}


@dataclass
class ImagingOutcome:
    result: ImagingResult
    highlight_png: bytes | None = None


def run_imaging_pipeline(modality: Modality, files: list[tuple[str, bytes]],
                         mri_sequence: str | None = None) -> ImagingOutcome:
    threshold = get_settings().imaging_confidence_threshold
    spec = SPECS[modality]
    pipe = PIPELINES[modality]

    pre = pipe.preprocess(files, mri_sequence)
    model = get_model(modality)
    distance = model.unfamiliarity(pre)
    if distance > REJECT_FACTOR:
        raise PipelineError(f"This image does not look like a liver {pipe.label.lower()} image, so it was not "
                            "analysed. Please check the file and the selected type.", "not_this_scan_type")
    unfamiliar = distance > 1
    per_slice = model.predict_slices(pre)
    probs = aggregate(per_slice, spec.aggregation)
    labels = list(model.labels)
    top = int(probs.argmax())
    confidence = float(probs[top])
    low = unfamiliar or confidence < threshold

    warnings = list(pre.warnings)
    if model.status == "demo_baseline":
        warnings.insert(0, "DEMO MODE: no trained weights were found for this modality, so an untrained "
                           "image-statistics heuristic produced this output. It is NOT a model prediction "
                           "and has no clinical meaning. Train a model with ml_pipelines/imaging to enable it.")
    warnings.append(f"Experimental / proposed component ({spec.dataset_context}). Not validated for clinical use.")
    if unfamiliar:
        warnings.append("Unfamiliar image: it looks different from every scan the model was trained on, so the "
                        "score cannot be trusted. Treat this output as inconclusive.")
    if confidence < threshold:
        warnings.append(f"Low confidence: {confidence:.0%} is below the {threshold:.0%} threshold. "
                        "Treat this output as inconclusive.")
    warnings.append("Confidence is the model's internal score, not clinical certainty.")

    summary = dict(pre.summary)
    if len(per_slice) > 1:
        summary["aggregation"] = spec.aggregation
        summary["per_slice_positive_prob"] = [round(float(p), 3) for p in per_slice[:, 1]]

    highlight, png = _highlight(model, pre, per_slice, labels)

    result = ImagingResult(
        modality=modality,
        model_name=model.name,
        model_status=model.status,
        experimental=True,
        predicted_class=labels[top],
        class_labels=labels,
        probabilities={lab: round(float(p), 4) for lab, p in zip(labels, probs)},
        confidence=round(confidence, 4),
        confidence_threshold=threshold,
        low_confidence=low,
        unfamiliar=unfamiliar,
        preprocessing=pre.steps,
        input_summary=summary,
        highlight=highlight,
        pipeline=pipe.name,
        warnings=warnings,
    )
    return ImagingOutcome(result, png)


def _highlight(model, pre: PreprocessedInput, per_slice, labels) -> tuple[ImagingHighlight | None, bytes | None]:
    """Highlight the slice with the highest score for the second (finding) class."""
    target_idx = 1
    slice_index = int(per_slice[:, target_idx].argmax())
    try:
        heat, max_drop = occlusion_map(model, pre, slice_index, target_idx)
        png = render_overlay(pre.slices[slice_index], heat)
    except Exception as exc:  # a highlight must never break the analysis itself
        log.warning("Imaging highlight failed: %s", exc)
        return None, None
    target = labels[target_idx]
    pretty = target.replace("_", " ")
    if model.status == "demo_baseline":
        note = (f"Shows which areas drove the DEMO heuristic's '{pretty}' score. It is not a trained model, "
                "so this map has no clinical meaning.")
    else:
        note = (f"Warm areas are where hiding a patch lowered the model's '{pretty}' score the most. "
                "This shows what the model reacted to, not a confirmed finding or lesion boundary.")
    if max_drop < 0.01:
        note += " No region changed the score noticeably, so the map is weak."
    if len(pre.slices) > 1:
        note += f" Slice {slice_index + 1} of {len(pre.slices)} analysed (highest '{pretty}' score)."
    return ImagingHighlight(method="Occlusion sensitivity (48 px patches, 24 px stride)",
                            target_class=target, slice_index=slice_index,
                            max_score_drop=round(max_drop, 4), note=note), png
