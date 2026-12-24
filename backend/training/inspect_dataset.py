"""Inspect the actual structure, formats, labels, dimensions, and counts of the local dataset."""

from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data" / "Mars-Shot-X-Dataset-"
OUTPUT_PATH = BASE_DIR / "evaluation" / "dataset_report.json"

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".dcm", ".dicom", ".nii", ".gz"}
TEXT_EXTS = {".md", ".txt", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".license"}


def detect_extension(path: Path) -> str:
    name_lower = path.name.lower()
    if name_lower.endswith(".nii.gz"):
        return ".nii.gz"
    return path.suffix.lower() or "(no ext)"


def inspect_dataset(root: Path) -> dict[str, Any]:
    if not root.exists():
        raise FileNotFoundError(f"Dataset directory not found: {root}")

    ext_counts: Counter[str] = Counter()
    folder_counts: Counter[str] = Counter()
    folder_ext_counts: dict[str, Counter[str]] = defaultdict(Counter)
    text_files: list[dict[str, Any]] = []
    image_dimensions: Counter[str] = Counter()
    image_modes: Counter[str] = Counter()
    corrupted_files: list[str] = []
    sample_paths_by_folder: dict[str, list[str]] = defaultdict(list)

    all_files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for fname in sorted(filenames):
            fpath = Path(dirpath) / fname
            all_files.append(fpath)

    for fpath in all_files:
        rel = fpath.relative_to(root)
        ext = detect_extension(fpath)
        ext_counts[ext] += 1

        folder_key = str(rel.parent) if str(rel.parent) != "." else "(root)"
        folder_counts[folder_key] += 1
        folder_ext_counts[folder_key][ext] += 1

        if len(sample_paths_by_folder[folder_key]) < 5:
            sample_paths_by_folder[folder_key].append(str(rel).replace("\\", "/"))

        if fpath.name.upper().startswith(("README", "LICENSE", "COPYING")) or ext in TEXT_EXTS:
            info: dict[str, Any] = {
                "path": str(rel).replace("\\", "/"),
                "size_bytes": fpath.stat().st_size,
            }
            if fpath.stat().st_size <= 50_000:
                try:
                    info["preview"] = fpath.read_text(encoding="utf-8", errors="replace")[:3000]
                except Exception as exc:
                    info["read_error"] = str(exc)
            text_files.append(info)

        if ext in {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff"}:
            try:
                with Image.open(fpath) as img:
                    image_dimensions[f"{img.width}x{img.height}"] += 1
                    image_modes[img.mode] += 1
            except Exception as exc:
                corrupted_files.append(f"{rel}: {exc}")

    report = {
        "dataset_root": str(root),
        "total_files": len(all_files),
        "extension_counts": dict(ext_counts.most_common()),
        "folder_file_counts": dict(sorted(folder_counts.items())),
        "folder_extensions": {k: dict(v) for k, v in sorted(folder_ext_counts.items())},
        "sample_paths_by_folder": dict(sorted(sample_paths_by_folder.items())),
        "image_dimensions_top20": dict(image_dimensions.most_common(20)),
        "image_modes": dict(image_modes.most_common()),
        "corrupted_image_count": len(corrupted_files),
        "corrupted_images": corrupted_files[:20],
        "metadata_and_text_files": text_files,
    }
    return report


def main() -> None:
    report = inspect_dataset(DATA_DIR)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"Total files: {report['total_files']}")
    print("Extensions:", report["extension_counts"])
    print("\nFolders:")
    for folder, count in report["folder_file_counts"].items():
        print(f"  {folder}: {count} files {report['folder_extensions'][folder]}")
    print("\nImage modes:", report["image_modes"])
    print("Top image dimensions:", dict(list(report["image_dimensions_top20"].items())[:10]))
    print(f"Corrupted images: {report['corrupted_image_count']}")
    print(f"\nMetadata/text files ({len(report['metadata_and_text_files'])}):")
    for tf in report["metadata_and_text_files"]:
        print(f"  - {tf['path']} ({tf['size_bytes']} bytes)")
        if "preview" in tf and tf["path"].lower().endswith((".md", ".txt", "license")):
            print("    --- preview ---")
            print(tf["preview"][:1000])
    print(f"\nSaved full report to: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
