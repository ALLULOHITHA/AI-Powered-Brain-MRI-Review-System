"""Routes for MRI upload, slice extraction, analysis, results, images, and radiologist sign-off."""

from __future__ import annotations

import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.config import (
    MAX_UPLOAD_SIZE_BYTES,
    MAX_UPLOAD_SIZE_MB,
    SUPPORTED_ALL_EXTENSIONS,
    UPLOADS_DIR,
)
from app.schemas.api_schemas import (
    AnalyzeRequest,
    RadiologistDecisionRequest,
    UploadResponse,
)
from app.services.inference_service import get_inference_service
from app.services.mri_loader import detect_file_format, extract_slices_from_upload
from app.utils.storage import delete_scan, get_scan, list_scans, upsert_scan

router = APIRouter()

_SAFE_ID_RE = re.compile(r"^[a-f0-9-]{8,64}$")


def _validate_scan_id(scan_id: str) -> str:
    if not _SAFE_ID_RE.match(scan_id):
        raise HTTPException(status_code=400, detail="Invalid scan identifier.")
    return scan_id


def _sanitize_filename(name: str) -> str:
    base = Path(name).name
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    return cleaned[:120] or "mri_scan"


@router.get("/scans")
def get_all_scans():
    records = list_scans()
    # Return compact list without full slice blobs for dashboard efficiency
    compact = []
    for r in records:
        item = {k: v for k, v in r.items() if k != "slices"}
        item["slice_preview_count"] = len(r.get("slices", []))
        compact.append(item)
    return {"scans": compact}


@router.post("/upload", response_model=UploadResponse)
async def upload_mri(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="Uploaded file must have a filename.")

    original_name = _sanitize_filename(file.filename)
    file_format = detect_file_format(original_name)
    if file_format not in SUPPORTED_ALL_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Unsupported file format '{file_format or 'unknown'}'. "
                "Supported formats: PNG, JPG, JPEG, BMP, TIF, TIFF, DICOM (.dcm/.dicom), "
                "NIfTI (.nii/.nii.gz), or ZIP archive of slices."
            ),
        )

    scan_id = str(uuid.uuid4())
    scan_dir = UPLOADS_DIR / scan_id
    raw_dir = scan_dir / "raw"
    slices_dir = scan_dir / "slices"
    temp_dir = scan_dir / "temp"
    raw_dir.mkdir(parents=True, exist_ok=True)
    slices_dir.mkdir(parents=True, exist_ok=True)

    raw_path = raw_dir / f"upload{file_format}"
    total_bytes = 0
    try:
        with raw_path.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_SIZE_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File exceeds the maximum allowed size of {MAX_UPLOAD_SIZE_MB} MB.",
                    )
                out.write(chunk)

        if total_bytes == 0:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")

        extracted, is_volumetric, warnings = extract_slices_from_upload(
            src_path=raw_path,
            file_format=file_format,
            slices_dir=slices_dir,
            temp_dir=temp_dir,
        )
    except HTTPException:
        shutil.rmtree(scan_dir, ignore_errors=True)
        raise
    except ValueError as exc:
        shutil.rmtree(scan_dir, ignore_errors=True)
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception:
        shutil.rmtree(scan_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail="Failed to process the uploaded MRI file.")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    total_slices = len(extracted)
    slice_records = [
        {
            "slice_number": sl.slice_number,
            "total_slices": total_slices,
            "filename": sl.filename,
            "image_url": f"/api/scans/{scan_id}/slices/{sl.slice_number}/image",
            "gradcam_url": None,
            "predicted_class": "Pending",
            "confidence": 0.0,
            "flag_status": "unclassified",
            "flag_label": "Pending Analysis",
            "probabilities": {},
            "slice_axis": sl.slice_axis,
            "notes": sl.source_meta,
        }
        for sl in extracted
    ]

    now_iso = datetime.now(timezone.utc).isoformat()
    record = {
        "scan_id": scan_id,
        "original_filename": original_name,
        "file_format": file_format,
        "file_size_bytes": total_bytes,
        "is_volumetric": is_volumetric,
        "slice_count": total_slices,
        "analyzed_slice_count": 0,
        "flagged_count": 0,
        "uncertain_count": 0,
        "normal_count": 0,
        "status": "uploaded",
        "created_at": now_iso,
        "analyzed_at": None,
        "model_info": None,
        "capability_note": None,
        "slices": slice_records,
        "summary": None,
        "radiologist_decision": None,
        "warnings": warnings,
    }
    upsert_scan(record)

    return UploadResponse(
        scan_id=scan_id,
        original_filename=original_name,
        file_format=file_format,
        file_size_bytes=total_bytes,
        slice_count=total_slices,
        is_volumetric=is_volumetric,
        status="uploaded",
        created_at=now_iso,
        message=f"Successfully extracted {total_slices} slice(s). Ready for analysis.",
    )


@router.post("/analyze")
def analyze_mri(req: AnalyzeRequest):
    scan_id = _validate_scan_id(req.scan_id)
    record = get_scan(scan_id)
    if not record:
        raise HTTPException(status_code=404, detail="Scan not found.")

    svc = get_inference_service()
    if not svc.is_loaded:
        raise HTTPException(
            status_code=503,
            detail=(
                "No trained model weights found in backend/trained_models/. "
                "Please run 'python backend/train.py' to train the model first."
            ),
        )

    slices_dir = UPLOADS_DIR / scan_id / "slices"
    gradcam_dir = UPLOADS_DIR / scan_id / "gradcam"
    gradcam_dir.mkdir(parents=True, exist_ok=True)

    flagged = 0
    uncertain = 0
    normal = 0
    updated_slices = []

    for sl in record.get("slices", []):
        snum = int(sl["slice_number"])
        img_path = slices_dir / f"slice_{snum:04d}.png"
        if not img_path.exists():
            updated_slices.append(sl)
            continue

        pred = svc.predict_slice(
            image_path=img_path,
            gradcam_output_path=gradcam_dir / f"gradcam_{snum:04d}.png",
            generate_gradcam=True,
        )
        status = pred["flag_status"]
        if status == "flagged":
            flagged += 1
        elif status == "uncertain":
            uncertain += 1
        elif status == "normal":
            normal += 1

        sl_copy = dict(sl)
        sl_copy.update(
            {
                "predicted_class": pred["predicted_class"],
                "confidence": pred["confidence"],
                "flag_status": status,
                "flag_label": pred["flag_label"],
                "probabilities": pred["probabilities"],
                "gradcam_url": (
                    f"/api/scans/{scan_id}/slices/{snum}/gradcam"
                    if pred.get("gradcam_saved")
                    else None
                ),
            }
        )
        updated_slices.append(sl_copy)

    record["slices"] = updated_slices
    record["analyzed_slice_count"] = len(updated_slices)
    record["flagged_count"] = flagged
    record["uncertain_count"] = uncertain
    record["normal_count"] = normal
    record["status"] = "analyzed"
    record["analyzed_at"] = datetime.now(timezone.utc).isoformat()
    record["model_info"] = {
        "architecture": svc.metadata.get("architecture"),
        "classes": svc.classes,
        "supervision_note": svc.metadata.get("supervision_note"),
        "trained_at": svc.metadata.get("trained_at"),
    }
    record["capability_note"] = svc.metadata.get("capability_note")
    record["summary"] = None  # invalidate any stale summary
    upsert_scan(record)
    return record


@router.get("/results/{scan_id}")
def get_results(scan_id: str):
    scan_id = _validate_scan_id(scan_id)
    record = get_scan(scan_id)
    if not record:
        raise HTTPException(status_code=404, detail="Scan not found.")
    return record


@router.get("/scans/{scan_id}/slices/{slice_number}/image")
def get_slice_image(scan_id: str, slice_number: int):
    scan_id = _validate_scan_id(scan_id)
    if slice_number < 1:
        raise HTTPException(status_code=400, detail="Invalid slice number.")
    path = (UPLOADS_DIR / scan_id / "slices" / f"slice_{slice_number:04d}.png").resolve()
    if not str(path).startswith(str(UPLOADS_DIR.resolve())) or not path.exists():
        raise HTTPException(status_code=404, detail="Slice image not found.")
    return FileResponse(path, media_type="image/png")


@router.get("/scans/{scan_id}/slices/{slice_number}/gradcam")
def get_slice_gradcam(scan_id: str, slice_number: int):
    scan_id = _validate_scan_id(scan_id)
    if slice_number < 1:
        raise HTTPException(status_code=400, detail="Invalid slice number.")
    path = (UPLOADS_DIR / scan_id / "gradcam" / f"gradcam_{slice_number:04d}.png").resolve()
    if not str(path).startswith(str(UPLOADS_DIR.resolve())) or not path.exists():
        raise HTTPException(status_code=404, detail="Grad-CAM overlay not found.")
    return FileResponse(path, media_type="image/png")


@router.post("/scans/{scan_id}/decision")
def save_decision(scan_id: str, req: RadiologistDecisionRequest):
    scan_id = _validate_scan_id(scan_id)
    record = get_scan(scan_id)
    if not record:
        raise HTTPException(status_code=404, detail="Scan not found.")

    record["radiologist_decision"] = {
        "decision": req.decision,
        "notes": req.notes.strip(),
        "reviewer_name": req.reviewer_name.strip(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    upsert_scan(record)
    return record


@router.delete("/scans/{scan_id}")
def remove_scan(scan_id: str):
    scan_id = _validate_scan_id(scan_id)
    deleted = delete_scan(scan_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Scan not found.")
    shutil.rmtree(UPLOADS_DIR / scan_id, ignore_errors=True)
    return {"deleted": True, "scan_id": scan_id}
