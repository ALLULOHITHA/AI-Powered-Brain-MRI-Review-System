"""Dataset loader and leakage-aware splitter for the Mars-Shot-X Brain MRI repository.

Automatically discovers class folders from the actual directory layout
(does NOT assume Normal/Abnormal folders). Deduplicates exact identical images
by SHA-256 hash before creating stratified train/val/test splits.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image
from sklearn.model_selection import train_test_split

SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff"}
IMAGE_NEGATIVE_NAMES = {"notumor", "no_tumor", "normal", "healthy", "negative"}


@dataclass
class DatasetItem:
    path: Path
    relative_path: str
    label_name: str
    label_idx: int
    sha256: str


def _discover_class_root(dataset_root: Path) -> Path:
    """Locate the directory containing class subfolders (e.g., Training/<class>/)."""
    if not dataset_root.exists():
        raise FileNotFoundError(
            f"Dataset folder not found at {dataset_root}. "
            "Run backend/training/dataset_downloader.py first."
        )

    training_dir = dataset_root / "Training"
    if training_dir.is_dir():
        return training_dir

    # Fall back to dataset_root if it directly contains class image subfolders
    subdirs = [d for d in dataset_root.iterdir() if d.is_dir() and d.name != ".git"]
    if any(
        any(p.suffix.lower() in SUPPORTED_EXTS for p in sd.iterdir() if p.is_file())
        for sd in subdirs
    ):
        return dataset_root

    raise FileNotFoundError(f"Could not find class image subfolders inside {dataset_root}")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_and_inspect_dataset(dataset_root: Path) -> tuple[list[DatasetItem], list[str], dict[str, Any]]:
    class_root = _discover_class_root(dataset_root)
    class_dirs = sorted(
        d for d in class_root.iterdir()
        if d.is_dir() and not d.name.startswith(".")
    )
    classes = [d.name for d in class_dirs]
    if len(classes) < 2:
        raise ValueError(f"Expected at least 2 class folders in {class_root}, found: {classes}")

    class_to_idx = {c: i for i, c in enumerate(classes)}

    items: list[DatasetItem] = []
    seen_hashes: set[str] = set()
    duplicates_removed = 0
    corrupted_count = 0
    raw_counts: Counter[str] = Counter()
    final_counts: Counter[str] = Counter()
    ext_counts: Counter[str] = Counter()
    mode_counts: Counter[str] = Counter()
    dim_counts: Counter[str] = Counter()
    filename_prefixes: Counter[str] = Counter()

    for cdir in class_dirs:
        cls_name = cdir.name
        label_idx = class_to_idx[cls_name]
        for fpath in sorted(cdir.rglob("*")):
            if not fpath.is_file() or fpath.suffix.lower() not in SUPPORTED_EXTS:
                continue
            raw_counts[cls_name] += 1
            ext_counts[fpath.suffix.lower()] += 1

            prefix_match = re.match(r"^([A-Za-z]+-[A-Za-z]+)", fpath.stem)
            if prefix_match:
                filename_prefixes[prefix_match.group(1)] += 1

            try:
                with Image.open(fpath) as img:
                    img.verify()
                with Image.open(fpath) as img:
                    mode_counts[img.mode] += 1
                    dim_counts[f"{img.width}x{img.height}"] += 1
            except Exception:
                corrupted_count += 1
                continue

            digest = _sha256_file(fpath)
            if digest in seen_hashes:
                duplicates_removed += 1
                continue
            seen_hashes.add(digest)

            rel = str(fpath.relative_to(dataset_root)).replace("\\", "/")
            items.append(
                DatasetItem(
                    path=fpath,
                    relative_path=rel,
                    label_name=cls_name,
                    label_idx=label_idx,
                    sha256=digest,
                )
            )
            final_counts[cls_name] += 1

    # Detect negative class (e.g., "notumor") for binary abnormal-flagging evaluation
    negative_class = next(
        (c for c in classes if c.lower() in IMAGE_NEGATIVE_NAMES),
        None,
    )

    stats: dict[str, Any] = {
        "dataset_root": str(dataset_root.name),
        "class_root": str(class_root.relative_to(dataset_root)).replace("\\", "/"),
        "classes": classes,
        "negative_class": negative_class,
        "positive_classes": [c for c in classes if c != negative_class] if negative_class else classes,
        "raw_total_images": sum(raw_counts.values()),
        "raw_class_counts": dict(raw_counts),
        "unique_valid_images": len(items),
        "class_counts": dict(final_counts),
        "duplicates_removed": duplicates_removed,
        "corrupted_images_skipped": corrupted_count,
        "extensions": dict(ext_counts),
        "image_modes": dict(mode_counts),
        "top_dimensions": dict(dim_counts.most_common(10)),
        "filename_prefixes": dict(filename_prefixes.most_common(10)),
        "has_patient_ids": False,
        "split_note": (
            "No patient or scan identifiers are present in the Mars-Shot-X repository filenames "
            "(e.g., Tr-glTr_0000.jpg). Exact duplicate images are removed via SHA-256 hashing "
            "before creating stratified train/validation/test splits."
        ),
        "supervision_note": (
            "Dataset provides folder-level 2D JPG class labels "
            f"({', '.join(classes)}) with no DICOM/NIfTI metadata, no patient IDs, "
            "and no volumetric slice-sequence annotations."
        ),
        "capability_note": (
            f"Model trained on 2D JPG images across {len(classes)} classes ({', '.join(classes)}). "
            "For multi-slice scans (DICOM/NIfTI/ZIP), each extracted slice is classified independently "
            "in 2D; this is research triage assistance, not validated 3D volumetric diagnosis."
        ),
    }
    return items, classes, stats


def split_dataset(
    items: list[DatasetItem],
    train_ratio: float = 0.70,
    val_ratio: float = 0.15,
    test_ratio: float = 0.15,
    seed: int = 42,
) -> tuple[list[DatasetItem], list[DatasetItem], list[DatasetItem]]:
    if abs((train_ratio + val_ratio + test_ratio) - 1.0) > 1e-6:
        raise ValueError("Split ratios must sum to 1.0")

    labels = [it.label_idx for it in items]
    train_items, temp_items = train_test_split(
        items,
        test_size=(val_ratio + test_ratio),
        stratify=labels,
        random_state=seed,
    )

    temp_labels = [it.label_idx for it in temp_items]
    rel_test = test_ratio / (val_ratio + test_ratio)
    val_items, test_items = train_test_split(
        temp_items,
        test_size=rel_test,
        stratify=temp_labels,
        random_state=seed,
    )
    return train_items, val_items, test_items
