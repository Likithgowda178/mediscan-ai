"""Pydantic models: the shared JSON contract between pipelines, DB, and frontend."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

DISCLAIMER = (
    "MediScan AI is an informational tool only. It does not diagnose, treat, or prescribe. "
    "Rule-based flags compare values against reference ranges; AI model outputs are "
    "experimental and confidence scores are not clinical certainty. Always consult a "
    "qualified healthcare professional about your results."
)


# ---------------------------------------------------------------- enums
class Category(str, Enum):
    BLOOD_TEST = "blood_test"
    LFT = "lft"
    IMAGING = "imaging"


class Modality(str, Enum):
    ULTRASOUND = "ultrasound"
    CT = "ct"
    MRI = "mri"


class Flag(str, Enum):
    LOW = "LOW"
    WITHIN = "WITHIN"
    HIGH = "HIGH"
    MISSING = "MISSING"              # expected test not found in report
    UNREADABLE = "UNREADABLE"        # found but value could not be read reliably
    UNSUPPORTED_UNIT = "UNSUPPORTED_UNIT"  # unit not in the supported conversion table
    NO_REFERENCE = "NO_REFERENCE"    # no printed range and no configured range


# ---------------------------------------------------------------- auth
class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    id: str
    name: str
    email: str
    created_at: str


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    user: UserOut


# ---------------------------------------------------------------- lab
class LabResult(BaseModel):
    key: str                          # canonical config key, e.g. "alt"
    name: str                         # display name, e.g. "ALT (SGPT)"
    raw_name: str | None = None       # text as printed
    raw_value: str | None = None
    raw_unit: str | None = None
    value: float | None = None        # standardized value
    unit: str | None = None           # standardized unit
    reference_low: float | None = None
    reference_high: float | None = None
    reference_source: Literal["report", "config", "none"] = "none"
    conversion_note: str | None = None
    flag: Flag
    page: int | None = None
    bbox: list[float] | None = None   # [x0, y0, x1, y1] in page/image pixel coordinates
    ocr_confidence: float | None = None
    notes: list[str] = []


class LabSection(BaseModel):
    extraction_method: str
    pages: int
    report_date: str | None = None
    results: list[LabResult]
    summary: dict[str, int]
    warnings: list[str] = []


# ---------------------------------------------------------------- imaging
class ImagingHighlight(BaseModel):
    """Occlusion-sensitivity map: which regions raise the model's score for `target_class`."""

    method: str
    target_class: str
    slice_index: int                  # 0-based index into the analysed slices
    max_score_drop: float             # largest drop in target probability when a patch is hidden
    note: str


class ImagingResult(BaseModel):
    modality: Modality
    model_name: str
    model_status: Literal["trained", "demo_baseline"]
    experimental: bool
    predicted_class: str
    class_labels: list[str]
    probabilities: dict[str, float]
    confidence: float
    confidence_threshold: float
    low_confidence: bool
    unfamiliar: bool = False          # unlike the images the model was trained on
    preprocessing: list[str]
    input_summary: dict
    highlight: ImagingHighlight | None = None
    pipeline: str | None = None       # e.g. "Pipeline 4 · CT Scan"
    warnings: list[str] = []


# ---------------------------------------------------------------- random forest
class RFPrediction(BaseModel):
    available: bool
    reason: str | None = None
    model_name: str = "RandomForestClassifier (ILPD-structured)"
    trained_on: str | None = None
    target_label: str = "ILPD 'liver patient' class (dataset label, not a diagnosis)"
    predicted_label: str | None = None
    probability: float | None = None
    vote_share: float | None = None
    confidence_threshold: float | None = None
    low_confidence: bool | None = None
    features_used: dict[str, float] = {}
    imputed_features: list[str] = []
    top_feature_importance: list[dict] = []
    warnings: list[str] = []


# ---------------------------------------------------------------- explanation
class Explanation(BaseModel):
    source: Literal["gemini", "fallback"]
    model: str | None = None
    summary: str
    items: list[dict] = []        # [{"key": ..., "name": ..., "text": ...}]
    imaging_note: str | None = None
    ml_note: str | None = None
    safety_filtered: bool = False
    notes: list[str] = []


# ---------------------------------------------------------------- analysis
class FileInfo(BaseModel):
    original_names: list[str]
    stored_names: list[str]
    kind: str


class Analysis(BaseModel):
    id: str
    user_id: str
    created_at: str
    category: Category
    modality: Modality | None = None
    patient_context: dict = {}
    file: FileInfo
    lab: LabSection | None = None
    imaging: ImagingResult | None = None
    rf_prediction: RFPrediction | None = None
    explanation: Explanation
    warnings: list[str] = []
    disclaimer: str = DISCLAIMER


class AnalysisSummary(BaseModel):
    id: str
    created_at: str
    category: Category
    modality: Modality | None = None
    original_names: list[str]
    headline: str
