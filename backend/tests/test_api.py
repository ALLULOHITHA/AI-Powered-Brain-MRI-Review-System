"""End-to-end live FastAPI server smoke test using real trained weights and unseen test data."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import nibabel as nib
import numpy as np
import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8019"


def wait_for_server(timeout: float = 20.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = requests.get(f"{BASE_URL}/api/health", timeout=2)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("FastAPI server failed to start in time.")


def main() -> None:
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8019",
            "--log-level",
            "warning",
        ],
        cwd=str(BACKEND_DIR),
    )
    try:
        wait_for_server()

        # 1. Health check
        r = requests.get(f"{BASE_URL}/api/health", timeout=5)
        assert r.status_code == 200, r.text
        health = r.json()
        assert health["status"] == "ok" and health["model_loaded"] is True, health
        print("HEALTH OK:", health)

        # 2. Evaluation metrics
        r = requests.get(f"{BASE_URL}/api/model/evaluation", timeout=5)
        assert r.status_code == 200 and r.json()["available"] is True
        ev = r.json()
        print(
            "EVALUATION OK:",
            "test_samples=", ev["test_metrics"]["test_samples"],
            "acc=", ev["test_metrics"]["accuracy"],
            "f1=", ev["test_metrics"]["f1_score"],
        )

        # 3. Dataset unseen test samples
        r = requests.get(f"{BASE_URL}/api/dataset/samples", timeout=5)
        assert r.status_code == 200 and len(r.json()["samples"]) >= 4
        print("SAMPLES OK:", len(r.json()["samples"]), "unseen test samples exposed")

        # 4. Unsupported file rejection
        r = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": ("notes.txt", b"hello", "text/plain")},
            timeout=10,
        )
        assert r.status_code == 400
        print("VALIDATION OK: unsupported format cleanly rejected (400)")

        # 5. Upload & analyze a real unseen test JPG + Grad-CAM + decision + summary
        manifest = json.loads((BACKEND_DIR / "evaluation" / "test_samples.json").read_text(encoding="utf-8"))
        sample_path = BACKEND_DIR / "data" / "Mars-Shot-X-Dataset-" / manifest[0]["relative_path"]
        r = requests.post(
            f"{BASE_URL}/api/upload",
            files={"file": (sample_path.name, sample_path.read_bytes(), "image/jpeg")},
            timeout=15,
        )
        assert r.status_code == 200, r.text
        scan_id = r.json()["scan_id"]
        print("UPLOAD JPG OK:", scan_id, "slices=", r.json()["slice_count"])

        r = requests.post(f"{BASE_URL}/api/analyze", json={"scan_id": scan_id}, timeout=30)
        assert r.status_code == 200, r.text
        res = r.json()
        sl = res["slices"][0]
        print(
            "ANALYZE JPG OK:",
            "true=", manifest[0]["true_class"],
            "pred=", sl["predicted_class"],
            "conf=", sl["confidence"],
            "flag=", sl["flag_status"],
            "gradcam=", bool(sl["gradcam_url"]),
        )
        assert sl["gradcam_url"], "Expected Grad-CAM URL to be generated"

        # Fetch slice image & Grad-CAM overlay
        img_r = requests.get(f"{BASE_URL}{sl['image_url']}", timeout=5)
        gcam_r = requests.get(f"{BASE_URL}{sl['gradcam_url']}", timeout=5)
        assert img_r.status_code == 200 and gcam_r.status_code == 200
        print("IMAGE & GRAD-CAM FETCH OK")

        # Save radiologist decision
        r = requests.post(
            f"{BASE_URL}/api/scans/{scan_id}/decision",
            json={"decision": "agree_flagged", "reviewer_name": "Smoke Test", "notes": "OK"},
            timeout=5,
        )
        assert r.status_code == 200 and r.json()["radiologist_decision"]["decision"] == "agree_flagged"
        print("DECISION SAVE OK")

        # Generate summary (template fallback inside sandbox with no network, Groq outside)
        r = requests.post(f"{BASE_URL}/api/generate-summary", json={"scan_id": scan_id}, timeout=30)
        assert r.status_code == 200 and r.json()["summary"] is not None
        print("SUMMARY OK: source=", r.json()["summary"]["source"])

        # Clean up temporary JPG scan
        r = requests.delete(f"{BASE_URL}/api/scans/{scan_id}", timeout=5)
        assert r.status_code == 200

        # 6. Upload & analyze a synthetic 3D NIfTI volume (3 slices)
        with tempfile.TemporaryDirectory() as tmp:
            nii_path = Path(tmp) / "test_vol.nii.gz"
            vol = np.zeros((64, 64, 5), dtype=np.float32)
            vol[16:48, 16:48, 1:4] = np.random.uniform(20, 220, (32, 32, 3)).astype(np.float32)
            nib.save(nib.Nifti1Image(vol, np.eye(4)), str(nii_path))
            r = requests.post(
                f"{BASE_URL}/api/upload",
                files={"file": ("test_vol.nii.gz", nii_path.read_bytes(), "application/gzip")},
                timeout=15,
            )
            assert r.status_code == 200, r.text
            nifti_id = r.json()["scan_id"]
            assert r.json()["slice_count"] == 3 and r.json()["is_volumetric"] is True

            r = requests.post(f"{BASE_URL}/api/analyze", json={"scan_id": nifti_id}, timeout=30)
            assert r.status_code == 200 and r.json()["analyzed_slice_count"] == 3
            print("NIFTI VOLUMETRIC ANALYZE OK: 3 slices analyzed")

            r = requests.delete(f"{BASE_URL}/api/scans/{nifti_id}", timeout=5)
            assert r.status_code == 200

        print("ALL END-TO-END LIVE SERVER TESTS PASSED!")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
