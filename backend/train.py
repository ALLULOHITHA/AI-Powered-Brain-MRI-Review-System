"""End-to-end training & unseen test evaluation pipeline for the Mars-Shot-X Brain MRI dataset.

Example usage:
    python backend/train.py --backbone resnet18 --epochs 8 --image-size 160
    python backend/train.py --backbone resnet50 --epochs 10 --image-size 224
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import DATA_DIR, EVALUATION_DIR, TRAINED_MODELS_DIR
from app.services.inference_service import (
    MODEL_METADATA_PATH,
    MODEL_WEIGHTS_PATH,
    build_model,
    get_eval_transform,
)
from training.dataset_loader import (
    DatasetItem,
    load_and_inspect_dataset,
    split_dataset,
)


def set_seed(seed: int = 42) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)


class MRIDataset(Dataset):
    def __init__(self, items: list[DatasetItem], transform: transforms.Compose) -> None:
        self.items = items
        self.transform = transform

    def __len__(self) -> int:
        return len(self.items)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, int]:
        item = self.items[index]
        with Image.open(item.path) as img:
            rgb = img.convert("RGB")
            tensor = self.transform(rgb)
        return tensor, item.label_idx


def get_train_transform(image_size: int) -> transforms.Compose:
    return transforms.Compose(
        [
            transforms.Resize((image_size, image_size)),
            transforms.RandomHorizontalFlip(p=0.5),
            transforms.RandomRotation(degrees=10),
            transforms.ColorJitter(brightness=0.12, contrast=0.12),
            transforms.ToTensor(),
            transforms.Normalize(
                mean=[0.485, 0.456, 0.406],
                std=[0.229, 0.224, 0.225],
            ),
        ]
    )


def evaluate_split(
    model: nn.Module,
    loader: DataLoader,
    criterion: nn.Module,
    device: torch.device,
) -> tuple[float, float, list[int], list[int], list[float]]:
    model.eval()
    total_loss = 0.0
    total_samples = 0
    y_true: list[int] = []
    y_pred: list[int] = []
    y_conf: list[float] = []

    with torch.no_grad():
        for images, labels in loader:
            images = images.to(device)
            labels = labels.to(device)
            logits = model(images)
            loss = criterion(logits, labels)
            probs = torch.softmax(logits, dim=1)
            conf, preds = torch.max(probs, dim=1)

            batch_size = labels.size(0)
            total_loss += float(loss.item()) * batch_size
            total_samples += batch_size
            y_true.extend(labels.cpu().tolist())
            y_pred.extend(preds.cpu().tolist())
            y_conf.extend(conf.cpu().tolist())

    avg_loss = total_loss / max(total_samples, 1)
    acc = accuracy_score(y_true, y_pred) if y_true else 0.0
    return avg_loss, float(acc), y_true, y_pred, y_conf


def compute_test_metrics(
    y_true: list[int],
    y_pred: list[int],
    classes: list[str],
    negative_class: str | None,
) -> dict[str, Any]:
    acc = float(accuracy_score(y_true, y_pred))
    precision, recall, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0
    )
    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(classes))))
    report = classification_report(
        y_true,
        y_pred,
        target_names=classes,
        output_dict=True,
        zero_division=0,
    )

    per_class = {
        cls: {
            "precision": round(float(report[cls]["precision"]), 4),
            "recall": round(float(report[cls]["recall"]), 4),
            "f1_score": round(float(report[cls]["f1-score"]), 4),
            "support": int(report[cls]["support"]),
        }
        for cls in classes
    }

    result: dict[str, Any] = {
        "test_samples": len(y_true),
        "accuracy": round(acc, 4),
        "precision": round(float(precision), 4),
        "recall": round(float(recall), 4),
        "f1_score": round(float(f1), 4),
        "averaging": "weighted (multi-class)",
        "confusion_matrix": cm.tolist(),
        "per_class": per_class,
    }

    # Also compute binary abnormal-vs-normal (notumor vs any tumor class) flagging metrics
    if negative_class and negative_class in classes:
        neg_idx = classes.index(negative_class)
        bin_true = [0 if y == neg_idx else 1 for y in y_true]
        bin_pred = [0 if y == neg_idx else 1 for y in y_pred]
        b_cm = confusion_matrix(bin_true, bin_pred, labels=[0, 1])
        tn, fp, fn, tp = (int(b_cm[0, 0]), int(b_cm[0, 1]), int(b_cm[1, 0]), int(b_cm[1, 1]))
        b_prec, b_rec, b_f1, _ = precision_recall_fscore_support(
            bin_true, bin_pred, average="binary", zero_division=0
        )
        result["false_positives"] = fp
        result["false_negatives"] = fn
        result["true_positives"] = tp
        result["true_negatives"] = tn
        result["binary_flagging_metrics"] = {
            "definition": f"Positive = any non-'{negative_class}' class; Negative = '{negative_class}'",
            "accuracy": round(float(accuracy_score(bin_true, bin_pred)), 4),
            "precision": round(float(b_prec), 4),
            "recall": round(float(b_rec), 4),
            "f1_score": round(float(b_f1), 4),
            "confusion_matrix": b_cm.tolist(),
            "false_positives": fp,
            "false_negatives": fn,
            "true_positives": tp,
            "true_negatives": tn,
        }

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Train and evaluate Brain MRI classifier")
    parser.add_argument("--backbone", choices=["resnet50", "resnet18", "custom_cnn"], default="custom_cnn")
    parser.add_argument("--pretrained", action="store_true", help="Use ImageNet pretrained weights for ResNet")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-3)
    parser.add_argument("--image-size", type=int, default=128)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    set_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Using device: {device}")

    print(f"Inspecting and loading dataset from: {DATA_DIR}")
    items, classes, ds_stats = load_and_inspect_dataset(DATA_DIR)
    print(f"Classes discovered ({len(classes)}): {classes}")
    print(f"Unique valid images: {len(items)} (duplicates removed: {ds_stats['duplicates_removed']}, corrupted: {ds_stats['corrupted_images_skipped']})")
    print(f"Class distribution: {ds_stats['class_counts']}")

    train_items, val_items, test_items = split_dataset(items, seed=args.seed)
    print(f"Splits -> train: {len(train_items)}, val: {len(val_items)}, test (unseen): {len(test_items)}")

    train_ds = MRIDataset(train_items, get_train_transform(args.image_size))
    val_ds = MRIDataset(val_items, get_eval_transform(args.image_size))
    test_ds = MRIDataset(test_items, get_eval_transform(args.image_size))

    train_loader = DataLoader(train_ds, batch_size=args.batch_size, shuffle=True, num_workers=0)
    val_loader = DataLoader(val_ds, batch_size=args.batch_size, shuffle=False, num_workers=0)
    test_loader = DataLoader(test_ds, batch_size=args.batch_size, shuffle=False, num_workers=0)

    # Inverse-frequency class weights for balanced training
    counts = np.bincount([it.label_idx for it in train_items], minlength=len(classes)).astype(np.float32)
    weights = counts.sum() / np.maximum(counts * len(classes), 1.0)
    class_weights = torch.tensor(weights, dtype=torch.float32, device=device)

    model, used_pretrained = build_model(args.backbone, num_classes=len(classes), pretrained=args.pretrained)
    model.to(device)
    print(f"Model: {args.backbone} (pretrained={used_pretrained}, input={args.image_size}x{args.image_size})")

    criterion = nn.CrossEntropyLoss(weight=class_weights)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(args.epochs, 1))

    TRAINED_MODELS_DIR.mkdir(parents=True, exist_ok=True)
    EVALUATION_DIR.mkdir(parents=True, exist_ok=True)

    best_val_acc = -1.0
    best_val_loss = float("inf")
    history: list[dict[str, Any]] = []
    t_start = time.time()

    for epoch in range(1, args.epochs + 1):
        model.train()
        running_loss = 0.0
        correct = 0
        total = 0

        for images, labels in train_loader:
            images = images.to(device)
            labels = labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            loss = criterion(logits, labels)
            loss.backward()
            optimizer.step()

            batch_size = labels.size(0)
            running_loss += float(loss.item()) * batch_size
            preds = logits.argmax(dim=1)
            correct += int((preds == labels).sum().item())
            total += batch_size

        scheduler.step()
        train_loss = running_loss / max(total, 1)
        train_acc = correct / max(total, 1)

        val_loss, val_acc, _, _, _ = evaluate_split(model, val_loader, criterion, device)
        history.append(
            {
                "epoch": epoch,
                "train_loss": round(train_loss, 4),
                "train_acc": round(train_acc, 4),
                "val_loss": round(val_loss, 4),
                "val_acc": round(val_acc, 4),
            }
        )
        print(
            f"Epoch {epoch:02d}/{args.epochs} | "
            f"train_loss={train_loss:.4f} train_acc={train_acc:.4f} | "
            f"val_loss={val_loss:.4f} val_acc={val_acc:.4f} | "
            f"elapsed={time.time() - t_start:.1f}s"
        )

        if val_acc > best_val_acc or (abs(val_acc - best_val_acc) < 1e-6 and val_loss < best_val_loss):
            best_val_acc = val_acc
            best_val_loss = val_loss
            torch.save(model.state_dict(), MODEL_WEIGHTS_PATH)

    # Load best validation checkpoint and evaluate strictly on UNSEEN test split
    model.load_state_dict(torch.load(MODEL_WEIGHTS_PATH, map_location=device, weights_only=True))
    test_loss, test_acc, y_true, y_pred, y_conf = evaluate_split(model, test_loader, criterion, device)
    test_metrics = compute_test_metrics(y_true, y_pred, classes, ds_stats.get("negative_class"))
    test_metrics["test_loss"] = round(test_loss, 4)

    print("\n=== HELD-OUT UNSEEN TEST RESULTS ===")
    print(f"Test samples: {test_metrics['test_samples']}")
    print(f"Accuracy:  {test_metrics['accuracy']:.4f}")
    print(f"Precision: {test_metrics['precision']:.4f}")
    print(f"Recall:    {test_metrics['recall']:.4f}")
    print(f"F1-score:  {test_metrics['f1_score']:.4f}")
    if "binary_flagging_metrics" in test_metrics:
        bm = test_metrics["binary_flagging_metrics"]
        print(
            f"Binary Flagging ({bm['definition']}): "
            f"Acc={bm['accuracy']:.4f}, P={bm['precision']:.4f}, R={bm['recall']:.4f}, "
            f"F1={bm['f1_score']:.4f}, FP={bm['false_positives']}, FN={bm['false_negatives']}"
        )

    trained_at = datetime.now(timezone.utc).isoformat()
    arch_display = (
        f"{args.backbone.upper()} ({'pretrained ImageNet' if used_pretrained else 'trained from scratch'})"
    )
    metadata = {
        "architecture": args.backbone,
        "architecture_display": arch_display,
        "pretrained": used_pretrained,
        "image_size": args.image_size,
        "classes": classes,
        "negative_class": ds_stats.get("negative_class"),
        "supervision_note": ds_stats["supervision_note"],
        "capability_note": ds_stats["capability_note"],
        "trained_at": trained_at,
        "best_val_accuracy": round(best_val_acc, 4),
        "test_accuracy": test_metrics["accuracy"],
    }
    MODEL_METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    evaluation_results = {
        "architecture": arch_display,
        "backbone_key": args.backbone,
        "input_size": f"{args.image_size}x{args.image_size}",
        "classes": classes,
        "negative_class": ds_stats.get("negative_class"),
        "trained_at": trained_at,
        "training_seconds": round(time.time() - t_start, 1),
        "epochs": args.epochs,
        "dataset_info": {
            "source_repo": "https://github.com/Sanvitha174/Mars-Shot-X-Dataset-",
            "raw_total_images": ds_stats["raw_total_images"],
            "unique_valid_images": ds_stats["unique_valid_images"],
            "duplicates_removed": ds_stats["duplicates_removed"],
            "corrupted_images_skipped": ds_stats["corrupted_images_skipped"],
            "train_count": len(train_items),
            "val_count": len(val_items),
            "test_count": len(test_items),
            "class_counts": ds_stats["class_counts"],
            "extensions": ds_stats["extensions"],
            "image_modes": ds_stats["image_modes"],
            "top_dimensions": ds_stats["top_dimensions"],
            "has_patient_ids": False,
            "split_strategy": "Deduplicated Stratified 70/15/15",
            "split_note": ds_stats["split_note"],
            "supervision_note": ds_stats["supervision_note"],
        },
        "training_history": history,
        "test_metrics": test_metrics,
    }
    eval_path = EVALUATION_DIR / "evaluation_results.json"
    eval_path.write_text(json.dumps(evaluation_results, indent=2), encoding="utf-8")

    # Export a few held-out unseen test sample references (one per class first) for quick UI testing
    demo_samples = []
    seen_cls = set()
    for it in test_items:
        if it.label_name not in seen_cls:
            seen_cls.add(it.label_name)
            demo_samples.append(
                {
                    "sample_id": f"test_{len(demo_samples) + 1}",
                    "relative_path": it.relative_path,
                    "true_class": it.label_name,
                }
            )
    for it in test_items:
        if len(demo_samples) >= 6:
            break
        if all(d["relative_path"] != it.relative_path for d in demo_samples):
            demo_samples.append(
                {
                    "sample_id": f"test_{len(demo_samples) + 1}",
                    "relative_path": it.relative_path,
                    "true_class": it.label_name,
                }
            )
    (EVALUATION_DIR / "test_samples.json").write_text(
        json.dumps(demo_samples, indent=2),
        encoding="utf-8",
    )

    print(f"\nSaved model weights to: {MODEL_WEIGHTS_PATH}")
    print(f"Saved evaluation results to: {eval_path}")


if __name__ == "__main__":
    main()
