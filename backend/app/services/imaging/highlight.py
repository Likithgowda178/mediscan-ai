"""Visual highlights for imaging outputs (FR12), via occlusion sensitivity.

Model-agnostic: a grey patch is slid over the analysed slice and the model is re-run.
Where hiding a patch lowers the score for the target class the most, the map is warmest.
It shows what the model reacted to. It is NOT a segmentation and not a confirmed finding.
"""

from __future__ import annotations

import cv2
import numpy as np

from app.services.imaging.preprocess import PreprocessedInput

PATCH = 48
STRIDE = 24
BATCH = 16          # keeps CNN memory small on CPU
PANEL = 384         # output panel size in pixels (each of original | overlay)


def _positions(size: int) -> list[int]:
    pos = list(range(0, size - PATCH + 1, STRIDE))
    if pos[-1] != size - PATCH:
        pos.append(size - PATCH)  # cover the last rows/columns too
    return pos


def occlusion_map(model, pre: PreprocessedInput, slice_index: int, target_idx: int) -> tuple[np.ndarray, float]:
    """Return (heat map in [0, 1] with the slice's shape, largest score drop)."""
    img = pre.slices[slice_index]
    hu = pre.hu_slices[slice_index] if pre.hu_slices else None
    h, w = img.shape
    boxes = [(y, x) for y in _positions(h) for x in _positions(w)]

    fill = float(img.mean())
    hu_fill = float(hu.mean()) if hu is not None else 0.0
    variants, hu_variants = [img], [hu]
    for y, x in boxes:
        o = img.copy()
        o[y:y + PATCH, x:x + PATCH] = fill
        variants.append(o)
        if hu is not None:  # the CT demo baseline reads Hounsfield units, so occlude those as well
            hh, hw = hu.shape
            oh = hu.copy()
            oh[int(y * hh / h):int((y + PATCH) * hh / h), int(x * hw / w):int((x + PATCH) * hw / w)] = hu_fill
            hu_variants.append(oh)

    probs = []
    for i in range(0, len(variants), BATCH):
        chunk = PreprocessedInput(slices=variants[i:i + BATCH], steps=[],
                                  hu_slices=hu_variants[i:i + BATCH] if hu is not None else None)
        probs.append(model.predict_slices(chunk)[:, target_idx])
    p = np.concatenate(probs)
    drops = p[0] - p[1:]

    heat = np.zeros((h, w), np.float32)
    count = np.zeros((h, w), np.float32)
    for (y, x), d in zip(boxes, drops):
        heat[y:y + PATCH, x:x + PATCH] += max(float(d), 0.0)
        count[y:y + PATCH, x:x + PATCH] += 1
    heat /= np.maximum(count, 1)
    heat = cv2.GaussianBlur(heat, (0, 0), 6)
    if heat.max() > 1e-6:
        heat /= heat.max()
    return heat, float(max(drops.max(), 0.0)) if len(drops) else 0.0


def render_overlay(img: np.ndarray, heat: np.ndarray) -> bytes:
    """PNG with two panels: the analysed slice, and the same slice with the heat map."""
    base = cv2.resize((np.clip(img, 0, 1) * 255).astype(np.uint8), (PANEL, PANEL), interpolation=cv2.INTER_LINEAR)
    base = cv2.cvtColor(base, cv2.COLOR_GRAY2BGR)
    hm = cv2.resize(heat, (PANEL, PANEL), interpolation=cv2.INTER_LINEAR)
    color = cv2.applyColorMap((hm * 255).astype(np.uint8), cv2.COLORMAP_JET)
    alpha = (np.clip((hm - 0.15) / 0.85, 0, 1) * 0.55)[..., None]
    overlay = (base * (1 - alpha) + color * alpha).astype(np.uint8)
    contours, _ = cv2.findContours((hm >= 0.6).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cv2.drawContours(overlay, contours, -1, (255, 255, 255), 2)
    gap = np.full((PANEL, 8, 3), 255, np.uint8)
    ok, buf = cv2.imencode(".png", np.hstack([base, gap, overlay]))
    return buf.tobytes() if ok else b""
