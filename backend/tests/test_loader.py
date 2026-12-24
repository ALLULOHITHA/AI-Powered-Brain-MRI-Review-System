"""Verification tests for multi-format MRI loader and FastAPI endpoints."""

from __future__ import annotations

import io
import sys
import tempfile
import zipfile
from pathlib import Path

import nibabel as nib
import numpy as np
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.mri_loader import extract_slices_from_upload


def test_png_and_zip_and_nifti_loaders() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        # 1. Single PNG
        png_path = root / "sample.png"
        arr = np.random.randint(0, 255, (128, 128), dtype=np.uint8)
        Image.fromarray(arr, mode="L").save(png_path)
        slices, is_vol, warnings = extract_slices_from_upload(
            png_path, ".png", root / "out_png", root / "tmp_png"
        )
        assert len(slices) == 1 and not is_vol and slices[0].image_path.exists()
        print("PNG loader OK:", len(slices), "slice(s)")

        # 2. NIfTI 3D volume (extracts non-empty axial slices)
        nii_path = root / "volume.nii.gz"
        vol = np.zeros((32, 32, 10), dtype=np.float32)
        vol[8:24, 8:24, 2:8] = np.random.uniform(10.0, 200.0, size=(16, 16, 6)).astype(np.float32)
        nib.save(nib.Nifti1Image(vol, np.eye(4)), str(nii_path))
        slices, is_vol, warnings = extract_slices_from_upload(
            nii_path, ".nii.gz", root / "out_nii", root / "tmp_nii"
        )
        assert len(slices) == 6 and is_vol
        print("NIfTI loader OK:", len(slices), "non-empty axial slices extracted")

        # 3. ZIP series of JPG slices
        zip_path = root / "series.zip"
        with zipfile.ZipFile(zip_path, "w") as zf:
            for i in range(4):
                buf = io.BytesIO()
                img_arr = np.random.randint(0, 255, (96, 96, 3), dtype=np.uint8)
                Image.fromarray(img_arr, mode="RGB").save(buf, format="JPEG")
                zf.writestr(f"slice_{i + 1:02d}.jpg", buf.getvalue())
        slices, is_vol, warnings = extract_slices_from_upload(
            zip_path, ".zip", root / "out_zip", root / "tmp_zip"
        )
        assert len(slices) == 4 and (is_vol is False)
        print("ZIP batch loader OK:", len(slices), "images extracted (is_verified_series=False)")


if __name__ == "__main__":
    test_png_and_zip_and_nifti_loaders()
    print("ALL LOADER TESTS PASSED")
