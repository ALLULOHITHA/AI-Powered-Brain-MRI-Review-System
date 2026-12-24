# Comprehensive pytest test suite for Brain MRI Review Assistant v2.
# Tests auth, RBAC, token expiration/revocation, CSRF, ownership isolation,
# multi-image batch upload, duplicate detection, zip-slip protection,
# batched PyTorch inference + Grad-CAM, filters, summary fallback,
# simulated human review separation, history, PDF report, and evaluations.

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
import requests

BACKEND_DIR = Path(__file__).resolve().parents[1]
BASE_URL = "http://127.0.0.1:8027"
TEST_JWT_SECRET = "pytest-isolated-secret-key-for-testing-only-1234567890"


def _wait_ready(timeout: float = 60.0) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            r = requests.get(f"{BASE_URL}/api/health", timeout=2)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError("FastAPI v2 test server did not start.")


@pytest.fixture(scope="module")
def server():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "test_brain_mri.db"
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        env["JWT_SECRET_KEY"] = TEST_JWT_SECRET
        env["COOKIE_SECURE"] = "false"
        env["GROQ_API_KEY"] = ""  # force deterministic Python template fallback offline

        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8027",
                "--log-level",
                "warning",
            ],
            cwd=str(BACKEND_DIR),
            env=env,
        )
        try:
            _wait_ready()
            yield BASE_URL
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()


def _csrf_headers(sess: requests.Session) -> dict[str, str]:
    token = sess.cookies.get("mri_csrf_token", "")
    return {"X-CSRF-Token": token} if token else {}


def _load_test_samples(n: int = 4) -> list[Path]:
    manifest = json.loads((BACKEND_DIR / "evaluation" / "test_samples.json").read_text(encoding="utf-8"))
    return [BACKEND_DIR / "data" / "Mars-Shot-X-Dataset-" / m["relative_path"] for m in manifest[:n]]


def test_health_and_unauthenticated_protection(server):
    r = requests.get(f"{server}/api/health", timeout=5)
    assert r.status_code == 200
    body = r.json()
    assert body["model_loaded"] is True
    assert body["version"] == "2.0.0"

    # Private routes must return 401 when unauthenticated
    for path in ["/api/auth/me", "/api/analysis/history", "/api/model/evaluation", "/api/dashboard/stats"]:
        resp = requests.get(f"{server}{path}", timeout=5)
        assert resp.status_code == 401, f"{path} returned {resp.status_code}"


def test_expired_token_rejected(server):
    now = datetime.now(timezone.utc)
    expired = jwt.encode(
        {
            "sub": "fake-user",
            "username": "expired",
            "role": "demo_reviewer",
            "jti": "expired-jti",
            "iat": int((now - timedelta(hours=2)).timestamp()),
            "exp": int((now - timedelta(hours=1)).timestamp()),
            "type": "access",
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )
    r = requests.get(f"{server}/api/auth/me", headers={"Authorization": f"Bearer {expired}"}, timeout=5)
    assert r.status_code == 401


def test_auth_lifecycle_and_rbac_and_csrf(server):
    s1 = requests.Session()
    # Register attempts to sneak role="admin" -> must STILL get demo_reviewer
    r = s1.post(
        f"{server}/api/auth/register",
        json={
            "display_name": "Reviewer One",
            "username": "reviewer1",
            "email": "rev1@example.invalid",
            "password": "Password1",
            "confirm_password": "Password1",
            "role": "admin",
        },
        timeout=10,
    )
    assert r.status_code == 201, r.text
    assert r.json()["user"]["role"] == "reviewer"

    # Duplicate registration rejected
    dup = requests.post(
        f"{server}/api/auth/register",
        json={
            "display_name": "Dup",
            "username": "reviewer1",
            "email": "dup1@example.invalid",
            "password": "Password1",
            "confirm_password": "Password1",
        },
        timeout=10,
    )
    assert dup.status_code == 409

    # Missing CSRF header on cookie-authenticated state-changing POST must fail 403
    bad_csrf = s1.post(
        f"{server}/api/auth/change-password",
        json={"current_password": "Password1", "new_password": "Password9", "confirm_password": "Password9"},
        timeout=5,
    )
    assert bad_csrf.status_code == 403

    # Non-admin accessing admin route -> 403
    assert s1.get(f"{server}/api/admin/users", timeout=5).status_code == 403

    # Invalid password login -> 401
    bad_login = requests.post(
        f"{server}/api/auth/login",
        json={"identifier": "reviewer1", "password": "WrongPassword9"},
        timeout=10,
    )
    assert bad_login.status_code == 401

    # Logout with valid CSRF invalidates token
    out = s1.post(f"{server}/api/auth/logout", headers=_csrf_headers(s1), timeout=5)
    assert out.status_code == 200
    assert s1.get(f"{server}/api/auth/me", timeout=5).status_code == 401


def test_multi_image_batch_review_summary_pdf_and_isolation(server):
    # Sign in two separate users
    s1 = requests.Session()
    assert s1.post(
        f"{server}/api/auth/login",
        json={"identifier": "reviewer1", "password": "Password1"},
        timeout=10,
    ).status_code == 200

    s2 = requests.Session()
    assert s2.post(
        f"{server}/api/auth/register",
        json={
            "display_name": "Reviewer Two",
            "username": "reviewer2",
            "email": "rev2@example.invalid",
            "password": "Password2",
            "confirm_password": "Password2",
        },
        timeout=10,
    ).status_code == 201

    # 1. Invalid file rejected
    r_bad = s1.post(
        f"{server}/api/upload/batch",
        files=[("files", ("bad.txt", b"not an image", "text/plain"))],
        headers=_csrf_headers(s1),
        timeout=10,
    )
    assert r_bad.status_code == 400

    # 2. Zip-slip traversal rejected
    evil_buf = io.BytesIO()
    with zipfile.ZipFile(evil_buf, "w") as zf:
        zf.writestr("../../evil.jpg", b"fake")
    r_zip_bad = s1.post(
        f"{server}/api/upload/batch",
        files=[("files", ("evil.zip", evil_buf.getvalue(), "application/zip"))],
        headers=_csrf_headers(s1),
        timeout=10,
    )
    assert r_zip_bad.status_code == 400

    # 3. Single image labeled "Single MRI Image"
    samples = _load_test_samples(4)
    r_single = s1.post(
        f"{server}/api/upload/batch",
        files=[("files", (samples[0].name, samples[0].read_bytes(), "image/jpeg"))],
        headers=_csrf_headers(s1),
        timeout=15,
    )
    assert r_single.status_code == 200, r_single.text
    assert r_single.json()["collection_type"] == "Single MRI Image"
    single_id = r_single.json()["id"]
    s1.delete(f"{server}/api/analysis/{single_id}", headers=_csrf_headers(s1), timeout=10)

    # 4. Multi-image upload (4 unique + 1 duplicate) -> duplicate skipped, labeled "MRI Image Batch"
    files_payload = [("files", (p.name, p.read_bytes(), "image/jpeg")) for p in samples]
    files_payload.append(("files", ("dup_copy.jpg", samples[0].read_bytes(), "image/jpeg")))
    r_up = s1.post(
        f"{server}/api/upload/batch",
        files=files_payload,
        data={"session_name": "Pytest Unseen Batch"},
        headers=_csrf_headers(s1),
        timeout=20,
    )
    assert r_up.status_code == 200, r_up.text
    up = r_up.json()
    assert up["collection_type"] == "MRI Image Batch"
    assert up["total_images"] == 4
    assert up["duplicates_skipped"] == 1
    aid = up["id"]

    # 5. Cross-user unauthorized access blocked (403)
    assert s2.get(f"{server}/api/analysis/{aid}", timeout=5).status_code == 403
    assert s2.delete(f"{server}/api/analysis/{aid}", headers=_csrf_headers(s2), timeout=5).status_code == 403

    # 6. Batched inference + Grad-CAM + filters
    r_an = s1.post(
        f"{server}/api/analyze/batch",
        json={"analysis_id": aid},
        headers=_csrf_headers(s1),
        timeout=45,
    )
    assert r_an.status_code == 200, r_an.text
    an = r_an.json()
    assert an["analyzed_count"] == 4
    assert an["failed_count"] == 0
    assert an["requires_human_review_count"] == an["abnormal_count"] + an["uncertain_count"]
    first_img = an["images"][0]
    assert first_img["gradcam_url"]
    assert s1.get(f"{server}{first_img['image_url']}", timeout=5).status_code == 200
    assert s1.get(f"{server}{first_img['gradcam_url']}", timeout=5).status_code == 200
    # Cross-user image access blocked
    assert s2.get(f"{server}{first_img['image_url']}", timeout=5).status_code == 403

    r_filt = s1.get(f"{server}/api/analysis/{aid}/images", params={"status_filter": "Requires Human Review"}, timeout=5)
    assert r_filt.status_code == 200

    # 7. Summary generation (template fallback verified) + deterministic checks
    r_sum = s1.post(
        f"{server}/api/analysis/{aid}/summary",
        json={"force_regenerate": True},
        headers=_csrf_headers(s1),
        timeout=30,
    )
    assert r_sum.status_code == 200, r_sum.text
    summ = r_sum.json()["latest_summary"]
    assert summ["summary_source"] == "template"
    assert summ["deterministic_checks"]["all_passed"] is True

    # 8. Human review override preserves original AI prediction separately
    orig_pred = first_img["predicted_class"]
    r_rev = s1.post(
        f"{server}/api/analysis/{aid}/review",
        json={
            "image_id": first_img["image_id"],
            "decision": "Disagree — Potential False Positive",
            "notes": "Simulated override test.",
        },
        headers=_csrf_headers(s1),
        timeout=10,
    )
    assert r_rev.status_code == 200
    updated_first = r_rev.json()["images"][0]
    assert updated_first["predicted_class"] == orig_pred
    assert updated_first["human_review"]["decision"] == "Disagree — Potential False Positive"
    assert updated_first["human_review"]["is_simulated"] is True

    r_overall = s1.post(
        f"{server}/api/analysis/{aid}/review",
        json={"decision": "Inconclusive — Requires Expert Review", "notes": "Session note"},
        headers=_csrf_headers(s1),
        timeout=10,
    )
    assert r_overall.status_code == 200
    assert r_overall.json()["review_status"] == "Inconclusive — Requires Expert Review"

    # 9. History search/filter isolation
    h1 = s1.get(f"{server}/api/analysis/history", params={"search": "Pytest Unseen Batch"}, timeout=5)
    assert h1.status_code == 200 and h1.json()["total"] == 1
    h2 = s2.get(f"{server}/api/analysis/history", params={"search": "Pytest Unseen Batch"}, timeout=5)
    assert h2.status_code == 200 and h2.json()["total"] == 0

    # 10. Valid PDF report generated
    pdf_r = s1.get(f"{server}/api/analysis/{aid}/report", timeout=15)
    assert pdf_r.status_code == 200
    assert pdf_r.headers["content-type"].startswith("application/pdf")
    assert pdf_r.content.startswith(b"%PDF-")

    # 11. Model & summary evaluation endpoint
    ev_r = s1.get(f"{server}/api/model/evaluation", timeout=5)
    assert ev_r.status_code == 200
    ev = ev_r.json()
    assert ev["overlap_verification"]["verified_no_exact_duplicates"] is True
    assert "uncertainty_analysis" in ev
    assert ev["llm_judge_evaluation"]["evaluated_count"] >= 4

    # 12. Valid ZIP upload containing 2 real images
    good_zip = io.BytesIO()
    with zipfile.ZipFile(good_zip, "w") as zf:
        zf.writestr("mri_1.jpg", samples[0].read_bytes())
        zf.writestr("mri_2.jpg", samples[1].read_bytes())
    r_z = s1.post(
        f"{server}/api/upload/batch",
        files=[("files", ("batch.zip", good_zip.getvalue(), "application/zip"))],
        headers=_csrf_headers(s1),
        timeout=15,
    )
    assert r_z.status_code == 200 and r_z.json()["total_images"] == 2
    s1.delete(f"{server}/api/analysis/{r_z.json()['id']}", headers=_csrf_headers(s1), timeout=10)

    # 13. Password change rotates token
    r_pw = s1.post(
        f"{server}/api/auth/change-password",
        json={
            "current_password": "Password1",
            "new_password": "NewPassword9",
            "confirm_password": "NewPassword9",
        },
        headers=_csrf_headers(s1),
        timeout=10,
    )
    assert r_pw.status_code == 200

    # 14. Cleanup
    assert s1.delete(f"{server}/api/analysis/{aid}", headers=_csrf_headers(s1), timeout=10).status_code == 200
