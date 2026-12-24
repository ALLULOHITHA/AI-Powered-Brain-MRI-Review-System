"""Audit held-out test set evaluation WITHOUT retraining the saved model.

Computes:
- Exact SHA-256 overlap verification across train / val / test splits (must be 0!)
- Full unseen test metrics WITHOUT silently excluding uncertain predictions
- Uncertain prediction count & % requiring human review at UNCERTAIN_HIGH threshold
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import DATA_DIR, EVALUATION_DIR, UNCERTAIN_HIGH
from app.services.inference_service import (
    STATUS_ABNORMAL,
    STATUS_NOT_FLAGGED,
    STATUS_UNCERTAIN,
    classify_prediction_status,
    get_inference_service,
)
from training.dataset_loader import load_and_inspect_dataset, split_dataset


def main() -> None:
    svc = get_inference_service()
    if not svc.is_loaded:
        raise RuntimeError("Saved trained model not loaded.")

    eval_path = EVALUATION_DIR / "evaluation_results.json"
    existing = json.loads(eval_path.read_text(encoding="utf-8"))

    items, classes, _stats = load_and_inspect_dataset(DATA_DIR)
    train_items, val_items, test_items = split_dataset(items, seed=42)

    train_hashes = {i.sha256 for i in train_items}
    val_hashes = {i.sha256 for i in val_items}
    test_hashes = {i.sha256 for i in test_items}

    overlap_train_val = len(train_hashes & val_hashes)
    overlap_train_test = len(train_hashes & test_hashes)
    overlap_val_test = len(val_hashes & test_hashes)

    # Run saved model across all unseen test images (never excluding uncertain samples!)
    y_true = []
    y_pred = []
    status_counts = {STATUS_ABNORMAL: 0, STATUS_UNCERTAIN: 0, STATUS_NOT_FLAGGED: 0}
    correct_when_certain = 0
    certain_total = 0

    for it in test_items:
        pred = svc.predict_slice(it.path, generate_gradcam=False)
        true_cls = it.label_name
        pred_cls = pred["predicted_class"]
        status = pred["prediction_status"]
        y_true.append(classes.index(true_cls))
        y_pred.append(classes.index(pred_cls))
        status_counts[status] = status_counts.get(status, 0) + 1
        if status != STATUS_UNCERTAIN:
            certain_total += 1
            if pred_cls == true_cls:
                correct_when_certain += 1

    total_test = len(test_items)
    requires_review = status_counts[STATUS_ABNORMAL] + status_counts[STATUS_UNCERTAIN]
    uncertain_count = status_counts[STATUS_UNCERTAIN]

    existing["overlap_verification"] = {
        "method": "SHA-256 content hash comparison across all splits",
        "train_val_overlap": overlap_train_val,
        "train_test_overlap": overlap_train_test,
        "val_test_overlap": overlap_val_test,
        "verified_no_exact_duplicates": (overlap_train_val + overlap_train_test + overlap_val_test) == 0,
    }
    existing["uncertainty_analysis"] = {
        "uncertain_threshold": UNCERTAIN_HIGH,
        "threshold_methodology": (
            f"Predictions with top-class uncalibrated softmax score < {UNCERTAIN_HIGH:.2f} "
            "are marked 'Uncertain' and routed to human review. ALL test samples (including "
            "uncertain ones) remain included in reported accuracy, precision, recall, and F1."
        ),
        "test_samples_total": total_test,
        "potentially_abnormal_count": status_counts[STATUS_ABNORMAL],
        "uncertain_count": uncertain_count,
        "not_flagged_count": status_counts[STATUS_NOT_FLAGGED],
        "requires_human_review_count": requires_review,
        "requires_human_review_pct": round((requires_review / max(total_test, 1)) * 100.0, 2),
        "uncertain_pct": round((uncertain_count / max(total_test, 1)) * 100.0, 2),
        "accuracy_including_uncertain": round(float(accuracy_score(y_true, y_pred)), 4),
        "certain_subset_accuracy_info_only": round(correct_when_certain / max(certain_total, 1), 4),
        "certain_subset_count": certain_total,
    }
    existing["metrics_disclaimer"] = (
        "MRI classification metrics are measured on the unseen held-out test split of the public "
        "Mars-Shot-X 2D JPG dataset (no patient IDs). They are completely separate from LLM summary "
        "quality scores and do not represent clinical diagnostic validation."
    )

    eval_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")

    # Export up to 12 diverse held-out unseen test sample paths for multi-image demo & summary eval
    by_class = {}
    for it in test_items:
        by_class.setdefault(it.label_name, []).append(it)
    demo = []
    for round_i in range(3):
        for cls in sorted(by_class):
            if round_i < len(by_class[cls]):
                it = by_class[cls][round_i]
                demo.append(
                    {
                        "sample_id": f"test_{len(demo) + 1}",
                        "relative_path": it.relative_path,
                        "true_class": it.label_name,
                    }
                )
    (EVALUATION_DIR / "test_samples.json").write_text(json.dumps(demo, indent=2), encoding="utf-8")

    print("Overlap check:", existing["overlap_verification"])
    print("Uncertainty analysis:", json.dumps(existing["uncertainty_analysis"], indent=2))
    print(f"Updated {eval_path} and exported {len(demo)} unseen test demo samples.")


if __name__ == "__main__":
    main()
