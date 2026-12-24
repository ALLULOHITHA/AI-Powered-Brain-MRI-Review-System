"""Protected multi-image MRI upload, batch inference, history, summary, human review, and PDF report routes."""

from __future__ import annotations

import json
import re
import shutil
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.config import (
    MAX_FILE_SIZE_BYTES,
    MAX_FILE_SIZE_MB,
    MAX_TOTAL_UPLOAD_BYTES,
    MAX_TOTAL_UPLOAD_MB,
    MAX_UPLOAD_FILES,
    PRIVATE_UPLOADS_DIR,
    SUPPORTED_ALL_EXTENSIONS,
    SUPPORTED_DICOM_EXTENSIONS,
    SUPPORTED_IMAGE_EXTENSIONS,
)
from app.database import get_db
from app.models.db_models import (
    AISummary,
    AnalysisSession,
    HumanReview,
    ImagePrediction,
    SummaryEvaluation,
    User,
)
from app.security import get_current_user
from app.services.groq_service import generate_batch_review_summary
from app.services.inference_service import (
    STATUS_ABNORMAL,
    STATUS_FAILED,
    STATUS_NOT_FLAGGED,
    STATUS_UNCERTAIN,
    get_inference_service,
)
from app.services.mri_loader import (
    detect_file_format,
    extract_dicom,
    extract_nifti,
    extract_standard_image,
    extract_zip_safe,
    natural_sort_key,
    sha256_file,
)
from app.services.pdf_service import generate_analysis_pdf

router = APIRouter()

_SAFE_ID_RE = re.compile(r"^[a-f0-9-]{8,64}$")

ALLOWED_DECISIONS = Literal[
    "Pending Review",
    "Agree — Needs Further Review",
    "Agree — Appears Unremarkable",
    "Disagree — Potential False Positive",
    "Disagree — Potential Missed Abnormality",
    "Inconclusive — Requires Expert Review",
    "Recommend Follow-Up Imaging",
]


class AnalyzeBatchRequest(BaseModel):
    analysis_id: str = Field(..., min_length=8, max_length=64)


class SummaryRequest(BaseModel):
    force_regenerate: bool = False


class HumanReviewRequest(BaseModel):
    image_id: Optional[str] = Field(default=None, max_length=64)
    decision: ALLOWED_DECISIONS
    notes: str = Field(default="", max_length=3000)


def _validate_id(val: str) -> str:
    if not _SAFE_ID_RE.match(val):
        raise HTTPException(status_code=400, detail="Invalid identifier format.")
    return val


def _sanitize_filename(name: str) -> str:
    base = Path(name).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned[:160] or "mri_image"


def _get_owned_analysis(analysis_id: str, user: User, db: Session) -> AnalysisSession:
    _validate_id(analysis_id)
    session = db.query(AnalysisSession).filter(AnalysisSession.id == analysis_id).first()
    if not session:
        raise HTTPException(status_code=404, detail="Analysis session not found.")
    if session.user_id != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="You do not have permission to access this analysis.")
    return session


def _serialize_review(r: Optional[HumanReview]) -> Optional[dict]:
    if r is None:
        return None
    rev_user = r.reviewer
    reviewer_full_name = (
        (rev_user.full_name or rev_user.display_name or rev_user.username).strip()
        if rev_user
        else (r.reviewer_username or "Unknown Reviewer")
    )
    return {
        "id": r.id,
        "analysis_id": r.analysis_id,
        "image_id": r.image_id,
        "reviewer_id": r.reviewer_id,
        "reviewer_full_name": reviewer_full_name,
        "reviewer_username": rev_user.username if rev_user else r.reviewer_username,
        "reviewer_email": rev_user.email if rev_user else None,
        "decision": r.decision,
        "notes": r.notes,
        "is_simulated": bool(r.is_simulated),
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "updated_at": r.updated_at.isoformat() if r.updated_at else None,
    }


def _serialize_summary(s: Optional[AISummary]) -> Optional[dict]:
    if s is None:
        return None
    latest_eval = s.evaluations[0] if s.evaluations else None
    eval_dict = None
    if latest_eval:
        det = None
        if latest_eval.deterministic_details_json:
            try:
                det = json.loads(latest_eval.deterministic_details_json)
            except Exception:
                det = None
        eval_dict = {
            "id": latest_eval.id,
            "evaluated": bool(latest_eval.evaluated),
            "evaluator_model": latest_eval.evaluator_model,
            "accuracy": latest_eval.accuracy_score,
            "completeness": latest_eval.completeness_score,
            "no_invented_findings": latest_eval.no_invented_findings_score,
            "clarity": latest_eval.clarity_score,
            "cautious_wording": latest_eval.cautious_wording_score,
            "average_score": latest_eval.average_score,
            "feedback": latest_eval.judge_feedback,
            "deterministic_pass": latest_eval.deterministic_pass,
            "deterministic_checks": det,
            "error": latest_eval.error_message,
            "created_at": latest_eval.created_at.isoformat() if latest_eval.created_at else None,
        }
    det_checks = None
    if s.deterministic_checks_json:
        try:
            det_checks = json.loads(s.deterministic_checks_json)
        except Exception:
            det_checks = None
    return {
        "id": s.id,
        "analysis_id": s.analysis_id,
        "generated_summary": s.generated_summary,
        "llm_model_name": s.llm_model_name,
        "summary_source": s.summary_source,
        "disclaimer": s.disclaimer,
        "deterministic_checks": det_checks,
        "evaluation": eval_dict,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


def _serialize_analysis(session: AnalysisSession, include_images: bool = True) -> dict:
    # Separate overall review vs per-image latest reviews
    overall_review = next((r for r in session.reviews if r.image_id is None), None)
    img_review_map: dict[str, HumanReview] = {}
    for r in session.reviews:
        if r.image_id and r.image_id not in img_review_map:
            img_review_map[r.image_id] = r

    warnings = []
    if session.warnings_json:
        try:
            warnings = json.loads(session.warnings_json)
        except Exception:
            warnings = []

    classes = []
    if session.model_classes_json:
        try:
            classes = json.loads(session.model_classes_json)
        except Exception:
            classes = []

    data = {
        "id": session.id,
        "user_id": session.user_id,
        "session_name": session.session_name,
        "collection_type": session.collection_type,
        "source_format": session.source_format,
        "is_verified_series": bool(session.is_verified_series),
        "total_images": session.total_images,
        "analyzed_count": session.analyzed_count,
        "abnormal_count": session.abnormal_count,
        "uncertain_count": session.uncertain_count,
        "not_flagged_count": session.not_flagged_count,
        "requires_human_review_count": int((session.abnormal_count or 0) + (session.uncertain_count or 0)),
        "failed_count": session.failed_count,
        "duplicates_skipped": session.duplicates_skipped,
        "status": session.status,
        "review_status": session.review_status,
        "model_architecture": session.model_architecture,
        "model_classes": classes,
        "capability_note": session.capability_note,
        "warnings": warnings,
        "processing_duration_seconds": session.processing_duration_seconds,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "analyzed_at": session.analyzed_at.isoformat() if session.analyzed_at else None,
        "overall_review": _serialize_review(overall_review),
        "latest_summary": _serialize_summary(session.summaries[0]) if session.summaries else None,
    }

    if include_images:
        imgs = []
        for im in session.images:
            probs = {}
            if im.probabilities_json:
                try:
                    probs = json.loads(im.probabilities_json)
                except Exception:
                    probs = {}
            imgs.append(
                {
                    "id": im.id,
                    "image_id": im.image_id,
                    "image_number": im.image_number,
                    "original_filename": im.original_filename,
                    "image_url": f"/api/analysis/{session.id}/images/{im.image_id}",
                    "gradcam_url": (
                        f"/api/analysis/{session.id}/images/{im.image_id}?gradcam=true"
                        if im.gradcam_relpath
                        else None
                    ),
                    "slice_axis": im.slice_axis,
                    "ordering_note": im.ordering_note,
                    "predicted_class": im.predicted_class,
                    "confidence_score": im.confidence_score,
                    "probabilities": probs,
                    "prediction_status": im.prediction_status,
                    "requires_human_review": bool(im.requires_human_review),
                    "processing_status": im.processing_status,
                    "error_message": im.error_message,
                    "human_review": _serialize_review(img_review_map.get(im.image_id)),
                }
            )
        data["images"] = imgs

    return data


@router.get("/dashboard/stats")
def dashboard_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AnalysisSession).filter(AnalysisSession.user_id == current_user.id)
    sessions = q.order_by(AnalysisSession.created_at.desc()).all()
    total_sessions = len(sessions)
    analyzed_sessions = [s for s in sessions if s.status == "analyzed"]
    total_images = sum(s.analyzed_count or 0 for s in analyzed_sessions)
    total_abnormal = sum(s.abnormal_count or 0 for s in analyzed_sessions)
    total_uncertain = sum(s.uncertain_count or 0 for s in analyzed_sessions)
    total_not_flagged = sum(s.not_flagged_count or 0 for s in analyzed_sessions)
    total_failed = sum(s.failed_count or 0 for s in analyzed_sessions)
    reviewed_sessions = sum(1 for s in sessions if s.review_status and s.review_status != "Pending Review")

    return {
        "total_sessions": total_sessions,
        "analyzed_sessions": len(analyzed_sessions),
        "images_analyzed": total_images,
        "potentially_abnormal": total_abnormal,
        "uncertain": total_uncertain,
        "requires_human_review": total_abnormal + total_uncertain,
        "not_flagged": total_not_flagged,
        "failed": total_failed,
        "reviewed_sessions": reviewed_sessions,
        "recent_sessions": [_serialize_analysis(s, include_images=False) for s in sessions[:6]],
    }


@router.post("/upload/batch")
async def upload_batch(
    files: list[UploadFile] = File(...),
    session_name: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not files:
        raise HTTPException(status_code=400, detail="Please select at least one MRI image or archive.")
    if len(files) > MAX_UPLOAD_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {MAX_UPLOAD_FILES} files allowed per batch upload.",
        )

    analysis_id = str(uuid.uuid4())
    session_dir = PRIVATE_UPLOADS_DIR / analysis_id
    raw_dir = session_dir / "raw"
    images_dir = session_dir / "images"
    temp_dir = session_dir / "temp"
    raw_dir.mkdir(parents=True, exist_ok=True)
    images_dir.mkdir(parents=True, exist_ok=True)
    temp_dir.mkdir(parents=True, exist_ok=True)

    # Sort uploaded files naturally by filename for deterministic display ordering
    sorted_uploads = sorted(files, key=lambda f: natural_sort_key(f.filename or ""))

    total_bytes = 0
    seen_hashes: set[str] = set()
    duplicates_skipped = 0
    warnings: list[str] = []
    extracted_records = []
    next_num = 1
    verified_series = False
    formats_seen: set[str] = set()

    try:
        for upload in sorted_uploads:
            if not upload.filename:
                continue
            orig_name = _sanitize_filename(upload.filename)
            ext = detect_file_format(orig_name)
            if ext not in SUPPORTED_ALL_EXTENSIONS:
                warnings.append(f"Skipped unsupported file '{orig_name}' ({ext or 'unknown'}).")
                continue

            formats_seen.add(ext)
            raw_path = raw_dir / f"{uuid.uuid4().hex[:10]}_{orig_name}"
            file_bytes = 0
            with raw_path.open("wb") as out:
                while True:
                    chunk = await upload.read(512 * 1024)
                    if not chunk:
                        break
                    file_bytes += len(chunk)
                    total_bytes += len(chunk)
                    if file_bytes > MAX_FILE_SIZE_BYTES and ext != ".zip" and ext not in (".nii", ".nii.gz"):
                        raw_path.unlink(missing_ok=True)
                        warnings.append(
                            f"Skipped '{orig_name}': exceeds {MAX_FILE_SIZE_MB} MB per-file limit."
                        )
                        file_bytes = -1
                        break
                    if total_bytes > MAX_TOTAL_UPLOAD_BYTES:
                        raise HTTPException(
                            status_code=413,
                            detail=f"Total upload exceeds {MAX_TOTAL_UPLOAD_MB} MB limit.",
                        )
                    out.write(chunk)

            if file_bytes <= 0:
                if file_bytes == 0:
                    warnings.append(f"Skipped empty file '{orig_name}'.")
                    raw_path.unlink(missing_ok=True)
                continue

            if len(extracted_records) >= MAX_UPLOAD_FILES:
                warnings.append(f"Reached {MAX_UPLOAD_FILES}-image limit; remaining files skipped.")
                break

            try:
                if ext in SUPPORTED_IMAGE_EXTENSIONS:
                    digest = sha256_file(raw_path)
                    if digest in seen_hashes:
                        duplicates_skipped += 1
                        continue
                    seen_hashes.add(digest)
                    item = extract_standard_image(raw_path, images_dir, display_name=orig_name, image_number=next_num)
                    extracted_records.append(item)
                    next_num += 1
                elif ext in SUPPORTED_DICOM_EXTENSIONS:
                    digest = sha256_file(raw_path)
                    if digest in seen_hashes:
                        duplicates_skipped += 1
                        continue
                    seen_hashes.add(digest)
                    slices, is_multi = extract_dicom(raw_path, images_dir, display_name=orig_name, start_index=next_num)
                    if is_multi and len(sorted_uploads) == 1:
                        verified_series = True
                    extracted_records.extend(slices)
                    next_num += len(slices)
                elif ext in (".nii", ".nii.gz"):
                    slices, nii_warnings = extract_nifti(raw_path, images_dir, display_name=orig_name, max_slices=MAX_UPLOAD_FILES - len(extracted_records))
                    warnings.extend(nii_warnings)
                    if len(sorted_uploads) == 1 and len(slices) > 1:
                        verified_series = True
                    extracted_records.extend(slices)
                    next_num += len(slices)
                elif ext == ".zip":
                    items, zip_series, zip_dupes, zip_warnings = extract_zip_safe(
                        raw_path, images_dir, temp_dir, start_index=next_num, seen_hashes=seen_hashes
                    )
                    warnings.extend(zip_warnings)
                    duplicates_skipped += zip_dupes
                    if zip_series and len(sorted_uploads) == 1:
                        verified_series = True
                    extracted_records.extend(items)
                    next_num += len(items)
            except ValueError as exc:
                warnings.append(str(exc))

        if duplicates_skipped > 0:
            warnings.append(f"Detected and skipped {duplicates_skipped} duplicate image(s) (SHA-256).")

        if not extracted_records:
            raise HTTPException(
                status_code=400,
                detail="No valid MRI images could be extracted. " + (" ".join(warnings) if warnings else ""),
            )

        # Enforce strict cap
        extracted_records = extracted_records[:MAX_UPLOAD_FILES]

        # Honest terminology: never call unrelated images a volumetric MRI Slice Series
        if verified_series:
            collection_type = "MRI Slice Series"
        elif len(extracted_records) == 1:
            collection_type = "Single MRI Image"
        else:
            collection_type = "MRI Image Batch"

        if len(formats_seen) == 1:
            src_fmt = next(iter(formats_seen))
        elif len(formats_seen) > 1:
            src_fmt = "mixed"
        else:
            src_fmt = "unknown"

        clean_name = (session_name or "").strip()[:140]
        if not clean_name:
            if len(sorted_uploads) == 1:
                clean_name = _sanitize_filename(sorted_uploads[0].filename or "MRI Upload")
            else:
                clean_name = f"{collection_type} ({len(extracted_records)} images)"

        session = AnalysisSession(
            id=analysis_id,
            user_id=current_user.id,
            session_name=clean_name,
            collection_type=collection_type,
            source_format=src_fmt,
            is_verified_series=verified_series,
            total_images=len(extracted_records),
            duplicates_skipped=duplicates_skipped,
            status="uploaded",
            review_status="Pending Review",
            warnings_json=json.dumps(warnings),
        )
        db.add(session)

        for idx, rec in enumerate(extracted_records, start=1):
            rel = str(rec.image_path.relative_to(PRIVATE_UPLOADS_DIR)).replace("\\", "/")
            db.add(
                ImagePrediction(
                    id=str(uuid.uuid4()),
                    analysis_id=analysis_id,
                    image_id=str(uuid.uuid4()),
                    image_number=idx,
                    original_filename=rec.filename,
                    storage_relpath=rel,
                    slice_axis=rec.slice_axis,
                    ordering_note=rec.ordering_note,
                    sha256=rec.sha256,
                    prediction_status="Pending",
                    requires_human_review=False,
                    processing_status="uploaded",
                )
            )
        db.commit()
        db.refresh(session)
        return _serialize_analysis(session, include_images=True)
    except HTTPException:
        shutil.rmtree(session_dir, ignore_errors=True)
        raise
    except Exception as exc:
        shutil.rmtree(session_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Failed to process uploaded MRI batch: {type(exc).__name__}")
    finally:
        shutil.rmtree(raw_dir, ignore_errors=True)
        shutil.rmtree(temp_dir, ignore_errors=True)


@router.post("/analyze/batch")
def analyze_batch(
    req: AnalyzeBatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_owned_analysis(req.analysis_id, current_user, db)
    svc = get_inference_service()
    if not svc.is_loaded:
        raise HTTPException(
            status_code=503,
            detail="Trained MRI model is not loaded. Run 'python backend/train.py' first.",
        )

    gradcam_dir = PRIVATE_UPLOADS_DIR / session.id / "gradcam"
    gradcam_dir.mkdir(parents=True, exist_ok=True)

    images = sorted(session.images, key=lambda im: im.image_number)
    batch_inputs = [
        (
            PRIVATE_UPLOADS_DIR / im.storage_relpath,
            gradcam_dir / f"gcam_{im.image_number:04d}.png",
        )
        for im in images
    ]

    t0 = time.perf_counter()
    predictions = svc.predict_batch(batch_inputs, batch_size=16, generate_gradcam=True)
    duration = round(time.perf_counter() - t0, 3)

    abnormal = 0
    uncertain = 0
    not_flagged = 0
    failed = 0

    for im, pred in zip(images, predictions):
        status = pred["prediction_status"]
        if status == STATUS_ABNORMAL:
            abnormal += 1
        elif status == STATUS_UNCERTAIN:
            uncertain += 1
        elif status == STATUS_NOT_FLAGGED:
            not_flagged += 1
        else:
            failed += 1

        im.predicted_class = pred["predicted_class"]
        im.confidence_score = pred["confidence"]
        im.probabilities_json = json.dumps(pred["probabilities"]) if pred["probabilities"] else None
        im.prediction_status = status
        im.requires_human_review = bool(pred["requires_human_review"])
        im.processing_status = pred["processing_status"]
        im.error_message = pred.get("error")
        if pred.get("gradcam_saved"):
            gcam_path = gradcam_dir / f"gcam_{im.image_number:04d}.png"
            im.gradcam_relpath = str(gcam_path.relative_to(PRIVATE_UPLOADS_DIR)).replace("\\", "/")

    session.analyzed_count = abnormal + uncertain + not_flagged
    session.abnormal_count = abnormal
    session.uncertain_count = uncertain
    session.not_flagged_count = not_flagged
    session.failed_count = failed
    session.status = "analyzed"
    session.model_architecture = svc.metadata.get("architecture_display") or svc.metadata.get("architecture")
    session.model_classes_json = json.dumps(svc.classes)
    session.capability_note = svc.metadata.get("capability_note")
    session.processing_duration_seconds = duration
    session.analyzed_at = datetime.now(timezone.utc)

    db.commit()
    db.refresh(session)
    return _serialize_analysis(session, include_images=True)


@router.get("/analysis/history")
def get_history(
    search: str = Query(default="", max_length=100),
    review_status: str = Query(default="all", max_length=64),
    date_from: Optional[str] = Query(default=None),
    date_to: Optional[str] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(AnalysisSession)
    if current_user.role != "admin":
        q = q.filter(AnalysisSession.user_id == current_user.id)

    if search.strip():
        pattern = f"%{search.strip()}%"
        q = q.filter(
            or_(
                AnalysisSession.session_name.ilike(pattern),
                AnalysisSession.id.ilike(pattern),
            )
        )

    if review_status and review_status.lower() != "all":
        q = q.filter(AnalysisSession.review_status == review_status)

    if date_from:
        try:
            dt_from = datetime.fromisoformat(date_from).replace(tzinfo=timezone.utc)
            q = q.filter(AnalysisSession.created_at >= dt_from)
        except ValueError:
            pass

    if date_to:
        try:
            dt_to = datetime.fromisoformat(date_to).replace(tzinfo=timezone.utc) + timedelta(days=1)
            q = q.filter(AnalysisSession.created_at < dt_to)
        except ValueError:
            pass

    total = q.count()
    items = (
        q.order_by(AnalysisSession.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
        "items": [_serialize_analysis(s, include_images=False) for s in items],
    }


@router.get("/analysis/{analysis_id}")
def get_analysis(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_owned_analysis(analysis_id, current_user, db)
    return _serialize_analysis(session, include_images=True)


@router.get("/analysis/{analysis_id}/images")
def get_analysis_images(
    analysis_id: str,
    status_filter: str = Query(default="all"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_owned_analysis(analysis_id, current_user, db)
    full = _serialize_analysis(session, include_images=True)
    imgs = full["images"]
    if status_filter == "Potentially Abnormal":
        imgs = [i for i in imgs if i["prediction_status"] == STATUS_ABNORMAL]
    elif status_filter == "Uncertain":
        imgs = [i for i in imgs if i["prediction_status"] == STATUS_UNCERTAIN]
    elif status_filter == "Not Flagged":
        imgs = [i for i in imgs if i["prediction_status"] == STATUS_NOT_FLAGGED]
    elif status_filter == "Requires Human Review":
        imgs = [i for i in imgs if i["requires_human_review"]]
    elif status_filter == "Analysis Failed":
        imgs = [i for i in imgs if i["prediction_status"] == STATUS_FAILED]
    return {"analysis_id": analysis_id, "images": imgs}


@router.get("/analysis/{analysis_id}/images/{image_id}")
def get_analysis_image_file(
    analysis_id: str,
    image_id: str,
    gradcam: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_owned_analysis(analysis_id, current_user, db)
    _validate_id(image_id)
    im = (
        db.query(ImagePrediction)
        .filter(ImagePrediction.analysis_id == session.id, ImagePrediction.image_id == image_id)
        .first()
    )
    if not im:
        raise HTTPException(status_code=404, detail="Image not found in this analysis session.")

    rel = im.gradcam_relpath if (gradcam and im.gradcam_relpath) else im.storage_relpath
    if not rel:
        raise HTTPException(status_code=404, detail="Requested image asset not available.")

    full_path = (PRIVATE_UPLOADS_DIR / rel).resolve()
    if not str(full_path).startswith(str(PRIVATE_UPLOADS_DIR.resolve())) or not full_path.exists():
        raise HTTPException(status_code=404, detail="Image file missing on server.")

    return FileResponse(full_path, media_type="image/png")


@router.post("/analysis/{analysis_id}/summary")
def generate_summary_endpoint(
    analysis_id: str,
    req: SummaryRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_owned_analysis(analysis_id, current_user, db)
    if session.status != "analyzed":
        raise HTTPException(status_code=400, detail="Run batch analysis before generating a summary.")

    if session.summaries and not req.force_regenerate:
        return _serialize_analysis(session, include_images=True)

    analysis_dict = _serialize_analysis(session, include_images=True)
    result = generate_batch_review_summary(analysis_dict, run_judge=True)

    summary_row = AISummary(
        id=str(uuid.uuid4()),
        analysis_id=session.id,
        generated_summary=result["text"],
        llm_model_name=result["model_used"],
        summary_source=result["source"],
        disclaimer=result["disclaimer"],
        deterministic_checks_json=json.dumps(result.get("deterministic_checks") or {}),
    )
    db.add(summary_row)
    db.flush()

    ev = result.get("evaluation") or {}
    det = ev.get("deterministic_checks") or result.get("deterministic_checks") or {}
    db.add(
        SummaryEvaluation(
            id=str(uuid.uuid4()),
            summary_id=summary_row.id,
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
    )
    db.commit()
    db.refresh(session)
    return _serialize_analysis(session, include_images=True)


@router.post("/analysis/{analysis_id}/review")
def submit_human_review(
    analysis_id: str,
    req: HumanReviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_owned_analysis(analysis_id, current_user, db)

    target_image_id: Optional[str] = None
    if req.image_id:
        _validate_id(req.image_id)
        im = (
            db.query(ImagePrediction)
            .filter(ImagePrediction.analysis_id == session.id, ImagePrediction.image_id == req.image_id)
            .first()
        )
        if not im:
            raise HTTPException(status_code=404, detail="Target image not found in this session.")
        target_image_id = im.image_id

    # Update existing review row for same (analysis, image, reviewer) or create new — never alters AI prediction!
    existing = (
        db.query(HumanReview)
        .filter(
            HumanReview.analysis_id == session.id,
            HumanReview.image_id == target_image_id,
            HumanReview.reviewer_id == current_user.id,
        )
        .first()
    )
    if existing:
        existing.decision = req.decision
        existing.notes = req.notes.strip()
        existing.reviewer_username = current_user.username
        existing.updated_at = datetime.now(timezone.utc)
    else:
        db.add(
            HumanReview(
                id=str(uuid.uuid4()),
                analysis_id=session.id,
                image_id=target_image_id,
                reviewer_id=current_user.id,
                reviewer_username=current_user.username,
                decision=req.decision,
                notes=req.notes.strip(),
                is_simulated=True,
            )
        )

    if target_image_id is None:
        session.review_status = req.decision

    db.commit()
    db.refresh(session)
    return _serialize_analysis(session, include_images=True)


@router.get("/analysis/{analysis_id}/report")
def download_pdf_report(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_owned_analysis(analysis_id, current_user, db)
    data = _serialize_analysis(session, include_images=True)
    pdf_bytes = generate_analysis_pdf(data)
    filename = f"mri_review_report_{session.id[:8]}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.delete("/analysis/{analysis_id}")
def delete_analysis(
    analysis_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = _get_owned_analysis(analysis_id, current_user, db)
    sid = session.id
    db.delete(session)
    db.commit()
    shutil.rmtree(PRIVATE_UPLOADS_DIR / sid, ignore_errors=True)
    return {"deleted": True, "analysis_id": sid}
