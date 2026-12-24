"""Routes for AI summary generation via Groq (with deterministic template fallback)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.schemas.api_schemas import GenerateSummaryRequest
from app.services.groq_service import generate_review_summary
from app.utils.storage import get_scan, upsert_scan

router = APIRouter()


@router.post("/generate-summary")
def create_summary(req: GenerateSummaryRequest):
    record = get_scan(req.scan_id)
    if not record:
        raise HTTPException(status_code=404, detail="Scan not found.")
    if record.get("status") != "analyzed":
        raise HTTPException(
            status_code=400,
            detail="Scan must be analyzed before generating a review summary.",
        )

    if record.get("summary") and not req.force_regenerate:
        return record

    summary = generate_review_summary(record, run_judge=True)
    record["summary"] = summary
    upsert_scan(record)
    return record
