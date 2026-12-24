"""Pydantic request and response schemas for the Brain MRI Review Assistant API."""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    scan_id: str = Field(..., min_length=1, max_length=100)


class GenerateSummaryRequest(BaseModel):
    scan_id: str = Field(..., min_length=1, max_length=100)
    force_regenerate: bool = False


class RadiologistDecisionRequest(BaseModel):
    decision: Literal["agree_flagged", "agree_normal", "needs_further_imaging", "pending_review"]
    notes: str = Field(default="", max_length=2000)
    reviewer_name: str = Field(default="", max_length=120)


class SlicePrediction(BaseModel):
    slice_number: int
    total_slices: int
    filename: str
    image_url: str
    gradcam_url: Optional[str] = None
    predicted_class: str
    confidence: float
    flag_status: Literal["normal", "flagged", "uncertain", "unclassified"]
    flag_label: str
    probabilities: dict[str, float] = Field(default_factory=dict)
    slice_axis: Optional[str] = None
    notes: Optional[str] = None


class SummaryEvaluation(BaseModel):
    evaluated: bool = False
    evaluator_model: Optional[str] = None
    accuracy: Optional[int] = None
    completeness: Optional[int] = None
    no_invented_findings: Optional[int] = None
    clarity: Optional[int] = None
    cautious_wording: Optional[int] = None
    average_score: Optional[float] = None
    feedback: Optional[str] = None
    error: Optional[str] = None


class ReviewSummary(BaseModel):
    source: Literal["groq", "template"]
    model_used: Optional[str] = None
    generated_at: str
    text: str
    sections: dict[str, Any] = Field(default_factory=dict)
    evaluation: Optional[SummaryEvaluation] = None
    disclaimer: str


class RadiologistDecision(BaseModel):
    decision: str
    notes: str = ""
    reviewer_name: str = ""
    updated_at: str


class UploadResponse(BaseModel):
    scan_id: str
    original_filename: str
    file_format: str
    file_size_bytes: int
    slice_count: int
    is_volumetric: bool
    status: str
    created_at: str
    message: str


class ScanRecord(BaseModel):
    scan_id: str
    original_filename: str
    file_format: str
    file_size_bytes: int
    is_volumetric: bool
    slice_count: int
    analyzed_slice_count: int = 0
    flagged_count: int = 0
    uncertain_count: int = 0
    normal_count: int = 0
    status: str
    created_at: str
    analyzed_at: Optional[str] = None
    model_info: Optional[dict[str, Any]] = None
    capability_note: Optional[str] = None
    slices: list[SlicePrediction] = Field(default_factory=list)
    summary: Optional[ReviewSummary] = None
    radiologist_decision: Optional[RadiologistDecision] = None
    warnings: list[str] = Field(default_factory=list)
