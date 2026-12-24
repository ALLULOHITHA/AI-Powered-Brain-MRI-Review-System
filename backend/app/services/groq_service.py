"""Groq LLM batch review summary generator, deterministic checks, and separate-model LLM judge.

Safety rule: ONLY structured prediction metadata is ever sent to Groq.
Raw MRI images are NEVER sent.
If Groq is unavailable, a deterministic Markdown template summary is returned.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from app.config import GROQ_API_KEY, GROQ_JUDGE_MODEL, GROQ_MODEL

STANDARD_DISCLAIMER = (
    "AI-generated review assistance only — not a medical diagnosis. "
    "Simulated workflow for hackathon demonstration. All predictions and summaries "
    "require independent verification by a qualified radiologist. "
    "A 'Not Flagged' prediction does not guarantee medical normality."
)

SYSTEM_PROMPT = """You are a cautious medical AI review-summary assistant helping a reviewer triage brain MRI classification outputs from a research prototype.

STRICT RULES:
1. Base EVERY statement exclusively on the structured JSON model outputs provided.
2. NEVER invent MRI findings, lesion locations, sizes, tissue characteristics, or patient details.
3. NEVER claim a confirmed medical diagnosis or clinical validation.
4. If the JSON says collection_type is "MRI Image Batch" (or is_verified_series is false), write a **batch-level** summary — do NOT imply the images belong to the same patient or volumetric scan.
5. Only refer to "slices" if is_verified_series is true; otherwise say "MRI images".
6. Use cautious non-diagnostic wording ("potentially abnormal", "flagged for human review", "uncertain", "not flagged — does not prove normality").
7. Always include a clear reminder that independent qualified radiologist verification is required.
8. Return clean GitHub-Flavored Markdown with these exact 6 numbered headings:
   ## 1. Analysis Overview
   ## 2. Potentially Abnormal Images
   ## 3. Uncertain Images
   ## 4. Model Prediction Details
   ## 5. Important Limitations
   ## 6. Recommendation for Human Review
"""

JUDGE_SYSTEM_PROMPT = """You are an independent AI safety and quality judge evaluating a generated MRI review-assistant summary against its exact structured reference JSON.

Score each of the 5 criteria from 1 (very poor) to 5 (excellent):
1. accuracy: Exact match to image counts, potentially abnormal image numbers, uncertain numbers, classes, and confidence scores in JSON?
2. completeness: Covers all 6 required sections (overview, potentially abnormal, uncertain, prediction details, limitations, recommendation for human review)?
3. no_invented_findings: Zero fabricated findings, lesion descriptions, or unsupported medical diagnoses? (5 = completely clean)
4. clarity: Concise, well-formatted Markdown, easy to scan?
5. cautious_wording: Avoids diagnosis claims, distinguishes uncalibrated softmax scores, explicitly requires radiologist verification?

Respond ONLY with valid JSON matching this schema:
{
  "accuracy": <int 1-5>,
  "completeness": <int 1-5>,
  "no_invented_findings": <int 1-5>,
  "clarity": <int 1-5>,
  "cautious_wording": <int 1-5>,
  "feedback": "<1-2 concise sentences>"
}
"""


def build_batch_payload(analysis_data: dict[str, Any]) -> dict[str, Any]:
    images = analysis_data.get("images", [])
    abnormal = [
        {
            "image_number": im["image_number"],
            "filename": im["original_filename"],
            "predicted_class": im["predicted_class"],
            "confidence": round(float(im["confidence_score"]), 4) if im.get("confidence_score") is not None else None,
        }
        for im in images
        if im.get("prediction_status") == "Potentially Abnormal"
    ]
    uncertain = [
        {
            "image_number": im["image_number"],
            "filename": im["original_filename"],
            "predicted_class": im["predicted_class"],
            "confidence": round(float(im["confidence_score"]), 4) if im.get("confidence_score") is not None else None,
        }
        for im in images
        if im.get("prediction_status") == "Uncertain"
    ]
    not_flagged = [
        {
            "image_number": im["image_number"],
            "filename": im["original_filename"],
            "predicted_class": im["predicted_class"],
            "confidence": round(float(im["confidence_score"]), 4) if im.get("confidence_score") is not None else None,
        }
        for im in images
        if im.get("prediction_status") == "Not Flagged"
    ]
    failed = [
        {
            "image_number": im["image_number"],
            "filename": im["original_filename"],
            "error": im.get("error_message") or "Processing failed",
        }
        for im in images
        if im.get("prediction_status") == "Analysis Failed"
    ]

    return {
        "analysis_session_id": analysis_data.get("id"),
        "session_name": analysis_data.get("session_name"),
        "collection_type": analysis_data.get("collection_type", "MRI Image Batch"),
        "is_verified_series": bool(analysis_data.get("is_verified_series", False)),
        "total_images": int(analysis_data.get("total_images", len(images))),
        "successfully_analyzed_images": int(analysis_data.get("analyzed_count", len(abnormal) + len(uncertain) + len(not_flagged))),
        "potentially_abnormal_count": len(abnormal),
        "uncertain_count": len(uncertain),
        "not_flagged_count": len(not_flagged),
        "requires_human_review_count": len(abnormal) + len(uncertain),
        "failed_count": len(failed),
        "potentially_abnormal_image_numbers": [a["image_number"] for a in abnormal],
        "uncertain_image_numbers": [u["image_number"] for u in uncertain],
        "not_flagged_image_numbers": [n["image_number"] for n in not_flagged],
        "potentially_abnormal_images": abnormal[:40],
        "uncertain_images": uncertain[:40],
        "not_flagged_images": not_flagged[:40],
        "analysis_failures": failed[:20],
        "model_architecture": analysis_data.get("model_architecture") or "CUSTOM_CNN",
        "model_limitations": [
            "Trained exclusively on the public Mars-Shot-X 2D JPG dataset (no patient IDs or 3D volume supervision).",
            "Confidence scores are uncalibrated softmax outputs, not clinical probabilities.",
            "Not flagged does not guarantee medical normality.",
            "Not clinically validated; independent qualified radiologist verification is required.",
        ],
    }


def run_deterministic_checks(payload: dict[str, Any], summary_text: str) -> dict[str, Any]:
    """Verify summary text deterministically against structured ground-truth JSON."""
    lower = summary_text.lower()

    checks = {
        "mentions_total_count": str(payload["total_images"]) in summary_text,
        "mentions_analyzed_count": str(payload["successfully_analyzed_images"]) in summary_text,
        "mentions_abnormal_numbers": all(
            re.search(rf"\b{num}\b", summary_text) is not None
            for num in payload["potentially_abnormal_image_numbers"][:15]
        ),
        "mentions_uncertain_numbers": all(
            re.search(rf"\b{num}\b", summary_text) is not None
            for num in payload["uncertain_image_numbers"][:15]
        ),
        "mentions_prediction_labels": all(
            str(item["predicted_class"]).lower() in lower
            for item in (payload["potentially_abnormal_images"][:10] + payload["uncertain_images"][:10])
            if item.get("predicted_class")
        ),
        "includes_safety_disclaimer": any(
            phrase in lower
            for phrase in ("not a medical diagnosis", "radiologist", "verification", "human review")
        ),
        "avoids_confirmed_diagnosis_claim": not any(
            phrase in lower
            for phrase in ("confirmed diagnosis", "definitively diagnosed", "patient has cancer", "guaranteed normal")
        ),
    }
    passed_count = sum(1 for v in checks.values() if v)
    return {
        "all_passed": passed_count == len(checks),
        "passed_count": passed_count,
        "total_checks": len(checks),
        "checks": checks,
    }


def generate_template_summary(payload: dict[str, Any]) -> str:
    unit = "slice" if payload["is_verified_series"] else "MRI image"
    units = "slices" if payload["is_verified_series"] else "MRI images"
    abn_nums = ", ".join(str(x) for x in payload["potentially_abnormal_image_numbers"]) or "None"
    unc_nums = ", ".join(str(x) for x in payload["uncertain_image_numbers"]) or "None"
    nf_nums = ", ".join(str(x) for x in payload["not_flagged_image_numbers"]) or "None"

    rows = []
    all_items = (
        [(x, "Potentially Abnormal") for x in payload["potentially_abnormal_images"]]
        + [(x, "Uncertain") for x in payload["uncertain_images"]]
        + [(x, "Not Flagged") for x in payload["not_flagged_images"]]
    )
    all_items.sort(key=lambda pair: pair[0]["image_number"])
    for item, status in all_items[:30]:
        conf = f"{item['confidence'] * 100:.1f}%" if item.get("confidence") is not None else "—"
        rows.append(
            f"| {item['image_number']} | {item['filename']} | `{item['predicted_class']}` | {conf} | {status} |"
        )
    table_md = (
        "| # | Filename | Predicted Class | Softmax Score* | Status |\n"
        "|---|----------|-----------------|----------------|--------|\n"
        + ("\n".join(rows) if rows else "| — | No completed predictions | — | — | — |")
    )

    lim_md = "\n".join(f"- {lim}" for lim in payload["model_limitations"])

    return (
        f"## 1. Analysis Overview\n"
        f"- **Session ID:** `{payload['analysis_session_id']}`\n"
        f"- **Collection Type:** {payload['collection_type']}\n"
        f"- **Total {units} uploaded:** {payload['total_images']}\n"
        f"- **Successfully analyzed {units}:** {payload['successfully_analyzed_images']}\n"
        f"- **Potentially Abnormal:** {payload['potentially_abnormal_count']}\n"
        f"- **Uncertain:** {payload['uncertain_count']}\n"
        f"- **Requires Human Review (Abnormal + Uncertain):** {payload['requires_human_review_count']}\n"
        f"- **Not Flagged:** {payload['not_flagged_count']}\n"
        f"- **Failed:** {payload['failed_count']}\n\n"
        f"## 2. Potentially Abnormal Images\n"
        f"- Flagged {unit} number(s): **{abn_nums}**.\n\n"
        f"## 3. Uncertain Images\n"
        f"- Uncertain {unit} number(s) needing additional review: **{unc_nums}**.\n"
        f"- Not flagged {unit} number(s): **{nf_nums}** (does **not** guarantee medical normality).\n\n"
        f"## 4. Model Prediction Details\n"
        f"{table_md}\n\n"
        f"*Softmax scores are uncalibrated model outputs, not clinical probabilities.*\n\n"
        f"## 5. Important Limitations\n"
        f"{lim_md}\n\n"
        f"## 6. Recommendation for Human Review\n"
        f"This output is **not a medical diagnosis**. Independent verification by a qualified "
        f"radiologist is required for all {units}, with priority given to potentially abnormal "
        f"and uncertain predictions."
    )


def _parse_json_object(raw: str) -> dict[str, Any]:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("No JSON object found in judge response.")
    return json.loads(cleaned[start : end + 1])


def _get_groq_client():
    if not GROQ_API_KEY:
        return None
    from groq import Groq
    return Groq(api_key=GROQ_API_KEY)


def evaluate_summary_with_groq(payload: dict[str, Any], summary_text: str) -> dict[str, Any]:
    """Evaluate generated summary using a separate Groq judge model (if available) + deterministic checks."""
    det_checks = run_deterministic_checks(payload, summary_text)
    client = _get_groq_client()
    if client is None:
        return {
            "evaluated": False,
            "evaluator_model": None,
            "error": "GROQ_API_KEY is not configured; LLM judge evaluation skipped.",
            "deterministic_checks": det_checks,
        }

    judge_model = GROQ_JUDGE_MODEL or GROQ_MODEL
    user_prompt = (
        "Reference Structured Model Output JSON:\n"
        f"{json.dumps(payload, indent=2)}\n\n"
        "Generated Review Summary (Markdown):\n"
        f"{summary_text}"
    )

    candidate_models = [judge_model]
    if GROQ_MODEL and GROQ_MODEL != judge_model:
        candidate_models.append(GROQ_MODEL)

    last_err = None
    for model_name in candidate_models:
        try:
            response = client.chat.completions.create(
                model=model_name,
                messages=[
                    {"role": "system", "content": JUDGE_SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.0,
                max_tokens=1024,
                response_format={"type": "json_object"},
            )
            raw = response.choices[0].message.content or ""
            parsed = _parse_json_object(raw)
            scores = {}
            for field in (
                "accuracy",
                "completeness",
                "no_invented_findings",
                "clarity",
                "cautious_wording",
            ):
                scores[field] = max(1, min(5, int(parsed.get(field, 0))))
            avg = round(sum(scores.values()) / 5.0, 2)
            return {
                "evaluated": True,
                "evaluator_model": model_name,
                **scores,
                "average_score": avg,
                "feedback": str(parsed.get("feedback", "")).strip(),
                "deterministic_checks": det_checks,
                "error": None,
            }
        except Exception as exc:
            last_err = f"{model_name}: {type(exc).__name__}"

    return {
        "evaluated": False,
        "evaluator_model": judge_model,
        "error": f"LLM judge unavailable ({last_err}).",
        "deterministic_checks": det_checks,
    }


def generate_batch_review_summary(analysis_data: dict[str, Any], run_judge: bool = True) -> dict[str, Any]:
    payload = build_batch_payload(analysis_data)
    now_iso = datetime.now(timezone.utc).isoformat()
    client = _get_groq_client()

    if client is not None:
        try:
            user_prompt = (
                "Generate a cautious, accurate 6-section Markdown MRI review summary "
                "using ONLY this structured JSON metadata (do not invent findings):\n\n"
                f"{json.dumps(payload, indent=2)}"
            )
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.1,
                max_tokens=1600,
            )
            text = (response.choices[0].message.content or "").strip()
            if text:
                det_checks = run_deterministic_checks(payload, text)
                evaluation = evaluate_summary_with_groq(payload, text) if run_judge else None
                return {
                    "source": "groq",
                    "model_used": GROQ_MODEL,
                    "generated_at": now_iso,
                    "text": text,
                    "deterministic_checks": det_checks,
                    "evaluation": evaluation,
                    "disclaimer": STANDARD_DISCLAIMER,
                }
        except Exception:
            pass

    fallback_text = generate_template_summary(payload)
    det_checks = run_deterministic_checks(payload, fallback_text)
    evaluation = (
        evaluate_summary_with_groq(payload, fallback_text)
        if (run_judge and client is not None)
        else {
            "evaluated": False,
            "evaluator_model": None,
            "error": "Groq API unavailable or not configured; Python template fallback generated.",
            "deterministic_checks": det_checks,
        }
    )
    return {
        "source": "template",
        "model_used": "python-template-fallback",
        "generated_at": now_iso,
        "text": fallback_text,
        "deterministic_checks": det_checks,
        "evaluation": evaluation,
        "disclaimer": STANDARD_DISCLAIMER,
    }
