"""Evaluate Groq batch review summaries across multiple unseen test scenarios.

Uses:
- A separate Groq judge model (GROQ_JUDGE_MODEL) when available
- Deterministic checks (counts, flagged numbers, uncertain numbers, labels, safety disclaimer)
- Strict separation note clarifying summary quality != medical diagnostic accuracy
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import DATA_DIR, EVALUATION_DIR, GROQ_API_KEY, GROQ_JUDGE_MODEL, GROQ_MODEL
from app.services.groq_service import generate_batch_review_summary
from app.services.inference_service import (
    STATUS_ABNORMAL,
    STATUS_NOT_FLAGGED,
    STATUS_UNCERTAIN,
    get_inference_service,
)


def _make_session(case_id: str, name: str, collection_type: str, is_series: bool, preds: list[dict], model_arch: str) -> dict:
    imgs = []
    for idx, p in enumerate(preds, start=1):
        imgs.append(
            {
                "image_number": idx,
                "original_filename": p["filename"],
                "predicted_class": p["predicted_class"],
                "confidence_score": p["confidence"],
                "prediction_status": p["prediction_status"],
                "error_message": None,
            }
        )
    return {
        "id": case_id,
        "session_name": name,
        "collection_type": collection_type,
        "is_verified_series": is_series,
        "total_images": len(imgs),
        "analyzed_count": len(imgs),
        "abnormal_count": sum(1 for i in imgs if i["prediction_status"] == STATUS_ABNORMAL),
        "uncertain_count": sum(1 for i in imgs if i["prediction_status"] == STATUS_UNCERTAIN),
        "not_flagged_count": sum(1 for i in imgs if i["prediction_status"] == STATUS_NOT_FLAGGED),
        "failed_count": 0,
        "model_architecture": model_arch,
        "images": imgs,
    }


def main() -> None:
    svc = get_inference_service()
    if not svc.is_loaded:
        raise RuntimeError("No trained model loaded.")

    samples = json.loads((EVALUATION_DIR / "test_samples.json").read_text(encoding="utf-8"))
    model_arch = svc.metadata.get("architecture_display") or svc.metadata.get("architecture")

    all_preds = []
    for s in samples[:10]:
        img_path = DATA_DIR / s["relative_path"]
        p = svc.predict_slice(img_path, generate_gradcam=False)
        p["filename"] = img_path.name
        all_preds.append(p)

    test_cases = [
        _make_session(
            "eval-case-single-1",
            "Single Unseen Image Case A",
            "Single MRI Image",
            False,
            all_preds[:1],
            model_arch,
        ),
        _make_session(
            "eval-case-batch-4",
            "Unseen Multi-Image Batch (4 images)",
            "MRI Image Batch",
            False,
            all_preds[:4],
            model_arch,
        ),
        _make_session(
            "eval-case-batch-6",
            "Unseen Multi-Image Batch (6 images)",
            "MRI Image Batch",
            False,
            all_preds[2:8],
            model_arch,
        ),
        _make_session(
            "eval-case-batch-8",
            "Unseen Multi-Image Batch (8 images)",
            "MRI Image Batch",
            False,
            all_preds[:8],
            model_arch,
        ),
    ]

    criteria = ["accuracy", "completeness", "no_invented_findings", "clarity", "cautious_wording"]
    cases_out = []

    for tc in test_cases:
        print(f"Generating & evaluating summary for {tc['id']} ({tc['total_images']} image(s))...")
        res = generate_batch_review_summary(tc, run_judge=True)
        ev = res.get("evaluation") or {}
        det = res.get("deterministic_checks") or {}
        cases_out.append(
            {
                "case_id": tc["id"],
                "session_name": tc["session_name"],
                "image_count": tc["total_images"],
                "source": res["source"],
                "generator_model": res["model_used"],
                "summary_preview": res["text"][:450],
                "deterministic_checks": det,
                "evaluation": ev,
            }
        )
        print(
            f"  source={res['source']} | det={det.get('passed_count')}/{det.get('total_checks')} "
            f"| judge_model={ev.get('evaluator_model')} | avg={ev.get('average_score')}"
        )

    evaluated = [c["evaluation"] for c in cases_out if c["evaluation"].get("evaluated")]
    mean_scores = {}
    overall_mean = None
    if evaluated:
        for crit in criteria:
            mean_scores[crit] = round(sum(e[crit] for e in evaluated) / len(evaluated), 2)
        overall_mean = round(sum(mean_scores.values()) / len(criteria), 2)

    det_all_pass_count = sum(1 for c in cases_out if c["deterministic_checks"].get("all_passed"))
    judge_models_used = sorted({c["evaluation"].get("evaluator_model") for c in cases_out if c["evaluation"].get("evaluator_model")})

    output = {
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "groq_configured": bool(GROQ_API_KEY),
        "generator_model": GROQ_MODEL if GROQ_API_KEY else None,
        "evaluator_model": ", ".join(judge_models_used) if judge_models_used else GROQ_JUDGE_MODEL,
        "separate_judge_model": any(m != GROQ_MODEL for m in judge_models_used),
        "evaluated_count": len(evaluated),
        "total_cases": len(cases_out),
        "deterministic_all_passed_count": det_all_pass_count,
        "mean_scores": mean_scores,
        "overall_mean": overall_mean,
        "methodology": (
            "Each summary is generated strictly from structured model prediction JSON (no MRI images) "
            "on unseen held-out test images, checked deterministically for exact counts, flagged/uncertain "
            "image numbers, labels, and safety disclaimers, and scored 1-5 by a separate Groq judge model "
            "when available. These scores evaluate text quality/safety ONLY — NOT medical diagnostic accuracy."
        ),
        "cases": cases_out,
    }
    out_path = EVALUATION_DIR / "summary_evaluation.json"
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"\nSaved multi-case summary evaluation to: {out_path}")


if __name__ == "__main__":
    main()
