"""Routes for real held-out model evaluation, LLM summary evaluation, and unseen test samples."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import DATA_DIR, EVALUATION_DIR
from app.database import get_db
from app.models.db_models import AISummary, AnalysisSession, SummaryEvaluation, User
from app.security import get_current_user
from app.services.groq_service import build_batch_payload, evaluate_summary_with_groq

router = APIRouter()


class EvaluateSummaryRequest(BaseModel):
    analysis_id: str
    summary_id: Optional[str] = None


def _load_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


@router.get("/model/evaluation")
def get_model_evaluation(_user: User = Depends(get_current_user)):
    metrics = _load_json(EVALUATION_DIR / "evaluation_results.json")
    if not metrics:
        return {
            "available": False,
            "message": (
                "No evaluation results found yet. Run 'python backend/train.py' "
                "to train and evaluate on unseen held-out test data."
            ),
        }

    llm_eval = _load_json(EVALUATION_DIR / "summary_evaluation.json")
    metrics["available"] = True
    metrics["llm_judge_evaluation"] = llm_eval
    return metrics


@router.post("/evaluation/summary")
def evaluate_existing_summary(
    req: EvaluateSummaryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.routes.analyses import _get_owned_analysis, _serialize_analysis

    session = _get_owned_analysis(req.analysis_id, current_user, db)
    if req.summary_id:
        summary = (
            db.query(AISummary)
            .filter(AISummary.id == req.summary_id, AISummary.analysis_id == session.id)
            .first()
        )
    else:
        summary = session.summaries[0] if session.summaries else None

    if not summary:
        raise HTTPException(status_code=404, detail="No AI summary found for this analysis session.")

    payload = build_batch_payload(_serialize_analysis(session, include_images=True))
    ev = evaluate_summary_with_groq(payload, summary.generated_summary)
    det = ev.get("deterministic_checks") or {}

    row = SummaryEvaluation(
        id=str(__import__("uuid").uuid4()),
        summary_id=summary.id,
        evaluator_model=ev.get("evaluator_model"),
        evaluated=bool(ev.get("evaluated")),
        accuracy_score=ev.get("accuracy"),
        completeness_score=ev.get("completeness"),
        no_invented_findings_score=ev.get("no_invented_findings"),
        clarity_score=ev.get("clarity"),
        cautious_wording_score=ev.get("cautious_wording"),
        average_score=ev.get("average_score"),
        judge_feedback=ev.get("feedback"),
        deterministic_pass=bool(det.get("all_passed")) if det else None,
        deterministic_details_json=json.dumps(det) if det else None,
        error_message=ev.get("error"),
    )
    db.add(row)
    db.commit()
    return {
        "summary_id": summary.id,
        "evaluation": ev,
        "note": "LLM summary quality scores evaluate text fidelity and safety, NOT medical diagnostic accuracy.",
    }


@router.get("/dataset/samples")
def list_test_samples(_user: User = Depends(get_current_user)):
    manifest = _load_json(EVALUATION_DIR / "test_samples.json")
    if not manifest or not isinstance(manifest, list):
        return {"samples": []}

    samples = []
    for item in manifest[:8]:
        rel = item.get("relative_path", "")
        full = (DATA_DIR / rel).resolve()
        if str(full).startswith(str(DATA_DIR.resolve())) and full.exists():
            samples.append(
                {
                    "sample_id": item["sample_id"],
                    "filename": full.name,
                    "split_label": "Held-out test sample",
                    "preview_url": f"/api/dataset/samples/{item['sample_id']}/image",
                }
            )
    return {"samples": samples[:6]}


@router.get("/dataset/samples/{sample_id}/image")
def get_test_sample_image(sample_id: str, _user: User = Depends(get_current_user)):
    manifest = _load_json(EVALUATION_DIR / "test_samples.json")
    if not manifest or not isinstance(manifest, list):
        raise HTTPException(status_code=404, detail="Test sample manifest not found.")
    match = next((m for m in manifest if m.get("sample_id") == sample_id), None)
    if not match:
        raise HTTPException(status_code=404, detail="Sample not found.")
    full = (DATA_DIR / match["relative_path"]).resolve()
    if not str(full).startswith(str(DATA_DIR.resolve())) or not full.exists():
        raise HTTPException(status_code=404, detail="Sample image file missing.")
    return FileResponse(full)
