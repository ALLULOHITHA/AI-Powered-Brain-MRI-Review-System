"""Multi-format MRI scan loader with safe ZIP extraction, duplicate detection, and natural ordering.

Supports:
- 2D image files: PNG, JPG, JPEG, BMP, TIF, TIFF
- DICOM files: .dcm, .dicom (single-frame or multi-frame)
- NIfTI volumes: .nii, .nii.gz (extracts non-empty axial slices)
- ZIP archives containing supported DICOM or 2D image files (with zip-slip, count, and size protection)

Important clinical honesty rules:
- NEVER generates fake slices from a single JPG image.
- Labels single/multi-file image uploads as 'MRI Image Batch' unless verified from a single volumetric scan.
- Uses natural filename sorting labeled as display order when scan metadata is unavailable.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

from app.config import (
    MAX_UPLOAD_FILES,
    MAX_ZIP_EXTRACT_BYTES,
    SUPPORTED_DICOM_EXTENSIONS,
    SUPPORTED_IMAGE_EXTENSIONS,
)


@dataclass
class ExtractedSlice:
    image_number: int
    filename: str
    image_path: Path
    sha256: str
    slice_axis: Optional[str] = None
    ordering_note: str = "Display order (natural filename)"
    source_meta: Optional[str] = None


def natural_sort_key(text: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


def detect_file_format(filename: str) -> str:
    lower = filename.lower()
    if lower.endswith(".nii.gz"):
        return ".nii.gz"
    return Path(lower).suffix


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _normalize_to_uint8(arr: np.ndarray) -> np.ndarray:
    arr = np.asarray(arr, dtype=np.float32)
    arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
    if arr.size == 0 or arr.max() <= arr.min():
        return np.zeros_like(arr, dtype=np.uint8)
    lo = float(np.percentile(arr, 1.0))
    hi = float(np.percentile(arr, 99.5))
    if hi <= lo:
        lo, hi = float(arr.min()), float(arr.max())
    scaled = np.clip((arr - lo) / max(hi - lo, 1e-6), 0.0, 1.0)
    return (scaled * 255.0).astype(np.uint8)


def _save_array_as_png(arr: np.ndarray, output_path: Path) -> None:
    if arr.ndim == 2:
        img = Image.fromarray(_normalize_to_uint8(arr), mode="L").convert("RGB")
    elif arr.ndim == 3 and arr.shape[2] in (3, 4):
        if arr.dtype != np.uint8:
            arr = _normalize_to_uint8(arr)
        img = Image.fromarray(arr[:, :, :3], mode="RGB")
    else:
        raise ValueError(f"Unsupported slice array shape: {arr.shape}")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")


def extract_standard_image(
    src_path: Path,
    out_dir: Path,
    display_name: str,
    image_number: int,
) -> ExtractedSlice:
    try:
        with Image.open(src_path) as img:
            rgb = img.convert("RGB")
            out_path = out_dir / f"img_{image_number:04d}.png"
            rgb.save(out_path, format="PNG")
    except Exception as exc:
        raise ValueError(f"Unable to read image '{display_name}': {exc}") from exc

    return ExtractedSlice(
        image_number=image_number,
        filename=display_name,
        image_path=out_path,
        sha256=sha256_file(src_path),
        slice_axis="2D Image",
        ordering_note="Display order (natural filename)",
    )


def extract_dicom(
    src_path: Path,
    out_dir: Path,
    display_name: str,
    start_index: int = 1,
) -> tuple[list[ExtractedSlice], bool]:
    try:
        import pydicom
    except ImportError as exc:
        raise ValueError("DICOM support requires 'pydicom', which is not installed.") from exc

    try:
        ds = pydicom.dcmread(str(src_path))
        pixels = ds.pixel_array.astype(np.float32)
    except Exception as exc:
        raise ValueError(f"Unable to decode DICOM file '{display_name}': {exc}") from exc

    slope = float(getattr(ds, "RescaleSlope", 1.0) or 1.0)
    intercept = float(getattr(ds, "RescaleIntercept", 0.0) or 0.0)
    pixels = pixels * slope + intercept

    instance_num = getattr(ds, "InstanceNumber", None)
    meta = f"Instance {instance_num}" if instance_num is not None else None
    digest = sha256_file(src_path)

    extracted: list[ExtractedSlice] = []
    if pixels.ndim == 2:
        out_path = out_dir / f"img_{start_index:04d}.png"
        _save_array_as_png(pixels, out_path)
        extracted.append(
            ExtractedSlice(
                image_number=start_index,
                filename=display_name,
                image_path=out_path,
                sha256=digest,
                slice_axis="DICOM 2D",
                ordering_note="DICOM InstanceNumber" if instance_num is not None else "Display order",
                source_meta=meta,
            )
        )
        return extracted, False

    if pixels.ndim == 3 and pixels.shape[2] in (3, 4) and pixels.shape[0] > 4:
        out_path = out_dir / f"img_{start_index:04d}.png"
        _save_array_as_png(pixels, out_path)
        extracted.append(
            ExtractedSlice(
                image_number=start_index,
                filename=display_name,
                image_path=out_path,
                sha256=digest,
                slice_axis="DICOM RGB",
                ordering_note="DICOM InstanceNumber" if instance_num is not None else "Display order",
                source_meta=meta,
            )
        )
        return extracted, False

    if pixels.ndim == 3:
        max_frames = min(pixels.shape[0], MAX_UPLOAD_FILES)
        for idx in range(max_frames):
            snum = start_index + idx
            out_path = out_dir / f"img_{snum:04d}.png"
            _save_array_as_png(pixels[idx], out_path)
            extracted.append(
                ExtractedSlice(
                    image_number=snum,
                    filename=f"{display_name} [frame {idx + 1}]",
                    image_path=out_path,
                    sha256=f"{digest}:frame{idx + 1}",
                    slice_axis="DICOM Multi-Frame",
                    ordering_note="Verified DICOM frame order",
                    source_meta=meta,
                )
            )
        return extracted, len(extracted) > 1

    raise ValueError(f"Unsupported DICOM pixel array shape: {pixels.shape}")


def extract_nifti(
    src_path: Path,
    out_dir: Path,
    display_name: str,
    max_slices: int = MAX_UPLOAD_FILES,
) -> tuple[list[ExtractedSlice], list[str]]:
    try:
        import nibabel as nib
    except ImportError as exc:
        raise ValueError("NIfTI support requires 'nibabel', which is not installed.") from exc

    warnings: list[str] = []
    try:
        nii = nib.load(str(src_path))
        canonical = nib.as_closest_canonical(nii)
        data = np.asarray(canonical.get_fdata(), dtype=np.float32)
    except Exception as exc:
        raise ValueError(f"Unable to read NIfTI file '{display_name}': {exc}") from exc

    if data.ndim == 4:
        warnings.append(f"4D NIfTI detected ({data.shape}); using volume index [..., 0].")
        data = data[..., 0]
    if data.ndim != 3:
        raise ValueError(f"Expected 3D NIfTI volume, got shape {data.shape}.")

    global_max = float(np.max(np.abs(data))) if data.size else 0.0
    threshold = global_max * 0.02
    non_empty = [
        z for z in range(data.shape[2])
        if data[:, :, z].std() > 1e-5 and float(np.max(np.abs(data[:, :, z]))) > threshold
    ]
    if not non_empty:
        non_empty = list(range(data.shape[2]))

    if len(non_empty) > max_slices:
        step = np.linspace(0, len(non_empty) - 1, max_slices, dtype=int)
        warnings.append(
            f"Volume has {len(non_empty)} non-empty axial slices; evenly sampled {max_slices} slices to respect MAX_UPLOAD_FILES."
        )
        non_empty = [non_empty[i] for i in step]

    v_lo = float(np.percentile(data, 1.0))
    v_hi = float(np.percentile(data, 99.5))
    if v_hi <= v_lo:
        v_lo, v_hi = float(data.min()), float(data.max())

    vol_digest = sha256_file(src_path)
    extracted: list[ExtractedSlice] = []
    for out_idx, z in enumerate(non_empty, start=1):
        sl = np.rot90(data[:, :, z])
        scaled = np.clip((sl - v_lo) / max(v_hi - v_lo, 1e-6), 0.0, 1.0)
        out_path = out_dir / f"img_{out_idx:04d}.png"
        Image.fromarray((scaled * 255.0).astype(np.uint8), mode="L").convert("RGB").save(out_path, format="PNG")
        extracted.append(
            ExtractedSlice(
                image_number=out_idx,
                filename=f"{display_name} [axial z={z + 1}]",
                image_path=out_path,
                sha256=f"{vol_digest}:z{z + 1}",
                slice_axis="Axial (RAS)",
                ordering_note="Verified NIfTI axial order",
            )
        )
    return extracted, warnings


def extract_zip_safe(
    src_path: Path,
    out_dir: Path,
    temp_dir: Path,
    start_index: int = 1,
    seen_hashes: Optional[set[str]] = None,
) -> tuple[list[ExtractedSlice], bool, int, list[str]]:
    """Safely extract supported MRI files from ZIP with zip-slip, count, size, and duplicate checks."""
    warnings: list[str] = []
    duplicates_skipped = 0
    if seen_hashes is None:
        seen_hashes = set()

    extract_root = temp_dir / f"zip_{start_index}"
    extract_root.mkdir(parents=True, exist_ok=True)
    resolved_root = extract_root.resolve()

    total_uncompressed = 0
    extracted_paths: list[Path] = []
    skipped_unsupported = 0

    try:
        with zipfile.ZipFile(src_path, "r") as zf:
            members = zf.infolist()
            for member in members:
                if member.is_dir():
                    continue
                name = member.filename
                base = Path(name).name
                if base.startswith(".") or "__MACOSX" in Path(name).parts:
                    continue

                # Zip-slip path traversal check
                target = (extract_root / name).resolve()
                if not str(target).startswith(str(resolved_root)):
                    raise ValueError("ZIP archive rejected: unsafe path traversal entry detected.")

                ext = Path(base).suffix.lower()
                if ext not in (SUPPORTED_IMAGE_EXTENSIONS | SUPPORTED_DICOM_EXTENSIONS):
                    skipped_unsupported += 1
                    continue

                if len(extracted_paths) >= MAX_UPLOAD_FILES:
                    warnings.append(
                        f"ZIP contains more than {MAX_UPLOAD_FILES} supported files; only the first {MAX_UPLOAD_FILES} were imported."
                    )
                    break

                total_uncompressed += member.file_size
                if total_uncompressed > MAX_ZIP_EXTRACT_BYTES:
                    raise ValueError(
                        f"ZIP uncompressed content exceeds safety limit of {MAX_ZIP_EXTRACT_BYTES // (1024 * 1024)} MB."
                    )

                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(member) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                extracted_paths.append(target)
    except zipfile.BadZipFile as exc:
        shutil.rmtree(extract_root, ignore_errors=True)
        raise ValueError(f"Corrupted or invalid ZIP archive '{src_path.name}'.") from exc

    if skipped_unsupported > 0:
        warnings.append(f"Skipped {skipped_unsupported} unsupported file(s) inside ZIP archive.")

    if not extracted_paths:
        shutil.rmtree(extract_root, ignore_errors=True)
        raise ValueError(
            "ZIP archive did not contain any supported MRI files (.jpg, .jpeg, .png, .bmp, .tif, .tiff, .dcm, .dicom)."
        )

    dicom_files = [p for p in extracted_paths if p.suffix.lower() in SUPPORTED_DICOM_EXTENSIONS]
    image_files = [p for p in extracted_paths if p.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS]

    out_items: list[ExtractedSlice] = []
    idx = start_index
    is_verified_series = False

    if dicom_files:
        def _dicom_sort(p: Path):
            try:
                import pydicom
                ds = pydicom.dcmread(str(p), stop_before_pixels=True)
                uid = str(getattr(ds, "SeriesInstanceUID", ""))
                inst = int(getattr(ds, "InstanceNumber", 0))
                return (0, uid, inst, natural_sort_key(p.name))
            except Exception:
                return (1, "", 0, natural_sort_key(p.name))

        sorted_dicoms = sorted(dicom_files, key=_dicom_sort)
        uids = set()
        for dcm in sorted_dicoms:
            try:
                import pydicom
                ds = pydicom.dcmread(str(dcm), stop_before_pixels=True)
                uid = getattr(ds, "SeriesInstanceUID", None)
                if uid:
                    uids.add(str(uid))
            except Exception:
                pass
        is_verified_series = len(uids) == 1 and len(sorted_dicoms) > 1

        for dcm in sorted_dicoms:
            d = sha256_file(dcm)
            if d in seen_hashes:
                duplicates_skipped += 1
                continue
            seen_hashes.add(d)
            try:
                slices, _ = extract_dicom(dcm, out_dir, display_name=dcm.name, start_index=idx)
                out_items.extend(slices)
                idx += len(slices)
            except ValueError as exc:
                warnings.append(str(exc))
    else:
        for img_path in sorted(image_files, key=lambda p: natural_sort_key(p.name)):
            d = sha256_file(img_path)
            if d in seen_hashes:
                duplicates_skipped += 1
                continue
            seen_hashes.add(d)
            try:
                item = extract_standard_image(img_path, out_dir, display_name=img_path.name, image_number=idx)
                out_items.append(item)
                idx += 1
            except ValueError as exc:
                warnings.append(str(exc))

    shutil.rmtree(extract_root, ignore_errors=True)
    return out_items, is_verified_series, duplicates_skipped, warnings


def extract_slices_from_upload(
    src_path: Path,
    file_format: str,
    slices_dir: Path,
    temp_dir: Path,
) -> tuple[list[ExtractedSlice], bool, list[str]]:
    """Backwards-compatible single-file extraction wrapper."""
    slices_dir.mkdir(parents=True, exist_ok=True)
    if file_format in SUPPORTED_IMAGE_EXTENSIONS:
        item = extract_standard_image(src_path, slices_dir, src_path.name, 1)
        return [item], False, []
    if file_format in SUPPORTED_DICOM_EXTENSIONS:
        items, is_series = extract_dicom(src_path, slices_dir, src_path.name, 1)
        return items, is_series, []
    if file_format in (".nii", ".nii.gz"):
        items, warnings = extract_nifti(src_path, slices_dir, src_path.name)
        return items, True, warnings
    if file_format == ".zip":
        items, is_series, dupes, warnings = extract_zip_safe(src_path, slices_dir, temp_dir, 1)
        if dupes:
            warnings.append(f"Skipped {dupes} duplicate image(s) inside ZIP.")
        return items, is_series, warnings
    raise ValueError(f"Unsupported file format '{file_format}'.")
